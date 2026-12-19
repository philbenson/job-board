package main

import (
	"bytes"
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/jackc/pgx/v5"

	"github.com/philbenson/job-board/fetcher/internal/ashby"
	"github.com/philbenson/job-board/fetcher/internal/fetch"
	"github.com/philbenson/job-board/fetcher/internal/greenhouse"
	"github.com/philbenson/job-board/fetcher/internal/lever"
	"github.com/philbenson/job-board/fetcher/internal/sources"
	"github.com/philbenson/job-board/fetcher/internal/testdb"
)

const parameterName = "/example/database-url"

func TestMain(m *testing.M) {
	testdb.Main(m)
}

// boards serves each source's fixture for every board but two: "larkspur"
// answers 502, and "stillwater" never answers. One address stands in for all
// three sources, since their paths differ.
func boards(t *testing.T) sources.Clients {
	t.Helper()
	mux := http.NewServeMux()
	for path, source := range map[string]string{
		"/v1/boards/{board}/jobs":        "greenhouse",
		"/v0/postings/{board}":           "lever",
		"/posting-api/job-board/{board}": "ashby",
	} {
		fixture, err := os.ReadFile("../../internal/" + source + "/testdata/board.json")
		if err != nil {
			t.Fatal(err)
		}
		mux.HandleFunc(path, func(w http.ResponseWriter, r *http.Request) {
			switch r.PathValue("board") {
			case "larkspur":
				http.Error(w, "oops", http.StatusBadGateway)
			case "stillwater":
				<-r.Context().Done()
			default:
				_, _ = w.Write(fixture)
			}
		})
	}
	server := httptest.NewServer(mux)
	t.Cleanup(server.Close)
	return sources.Clients{
		Greenhouse: greenhouse.Client{BaseURL: server.URL},
		Lever:      lever.Client{BaseURL: server.URL},
		Ashby:      ashby.Client{BaseURL: server.URL},
	}
}

// scheduled is the function as Lambda would start it, for these boards, with
// a parameter store that answers from values in turn, the last one again.
type scheduled struct {
	*function
	environment map[string]string
	logs        bytes.Buffer
	reads       []string
}

func schedule(t *testing.T, boardTokens string, answers ...func() (string, error)) *scheduled {
	t.Helper()
	s := &scheduled{environment: map[string]string{
		"DATABASE_URL_PARAMETER": parameterName,
		"GREENHOUSE_BOARDS":      boardTokens,
		"DATABASE_URL":           "postgresql://never:read@db.example.com/never",
	}}
	s.function = &function{
		getenv: func(name string) string { return s.environment[name] },
		readParameter: func(_ context.Context, name string) (string, error) {
			answer := answers[min(len(s.reads), len(answers)-1)]
			s.reads = append(s.reads, name)
			return answer()
		},
		logs:    &s.logs,
		clients: boards(t),
	}
	return s
}

func holding(value string) func() (string, error) {
	return func() (string, error) { return value, nil }
}

// recorded is each attempt in fetch_runs as "board outcome failure", in order.
// The tables are emptied when the test ends.
func recorded(t *testing.T) []string {
	t.Helper()
	ctx := context.Background()
	conn, err := pgx.Connect(ctx, testdb.URL())
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close(ctx)
	rows, err := conn.Query(ctx, "SELECT concat_ws(' ', board, outcome, failure) FROM fetch_runs ORDER BY id")
	if err != nil {
		t.Fatal(err)
	}
	runs, err := pgx.CollectRows(rows, pgx.RowTo[string])
	if err != nil {
		t.Fatal(err)
	}
	if _, err := conn.Exec(ctx, "TRUNCATE postings, fetch_runs CASCADE"); err != nil {
		t.Fatal(err)
	}
	return runs
}

func TestFetchesEveryBoardAndReadsTheParameterOnlyOnceHoweverManyRuns(t *testing.T) {
	s := schedule(t, "ottermere,quillfeather", holding(encryptedDatabaseURL(t)))
	for range 2 {
		if err := s.handle(context.Background()); err != nil {
			t.Fatalf("%v; log:\n%s", err, &s.logs)
		}
	}
	want := []string{"ottermere succeeded", "quillfeather succeeded", "ottermere succeeded", "quillfeather succeeded"}
	if got := recorded(t); !slices.Equal(got, want) {
		t.Errorf("recorded %q, want %q", got, want)
	}
	if !slices.Equal(s.reads, []string{parameterName}) {
		t.Errorf("read the parameters %q, want %q once", s.reads, parameterName)
	}
}

func TestFetchesTheBoardsOfEverySource(t *testing.T) {
	s := schedule(t, "ottermere", holding(encryptedDatabaseURL(t)))
	s.environment["LEVER_BOARDS"] = "quillfeather"
	s.environment["ASHBY_BOARDS"] = "marrowby"
	if err := s.handle(context.Background()); err != nil {
		t.Fatalf("%v; log:\n%s", err, &s.logs)
	}
	want := []string{"ottermere succeeded", "quillfeather succeeded", "marrowby succeeded"}
	if got := recorded(t); !slices.Equal(got, want) {
		t.Errorf("recorded %q, want %q", got, want)
	}
	for _, source := range []string{"source=greenhouse", "source=lever", "source=ashby"} {
		if !strings.Contains(s.logs.String(), source) {
			t.Errorf("no line names %s:\n%s", source, &s.logs)
		}
	}
}

// paste adds one person's live link to a posting on this board, and takes the
// person away when the test ends.
func paste(t *testing.T, source, board string) {
	t.Helper()
	ctx := context.Background()
	conn, err := pgx.Connect(ctx, testdb.URL())
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close(ctx)
	if _, err := conn.Exec(ctx, `
		WITH person AS (INSERT INTO people (clerk_user_id) VALUES ('user_links') RETURNING id)
		INSERT INTO pasted_links (person_id, source, board, external_id)
		SELECT id, $1, $2, '1001' FROM person`, source, board); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		conn, err := pgx.Connect(ctx, testdb.URL())
		if err != nil {
			t.Fatal(err)
		}
		defer conn.Close(ctx)
		if _, err := conn.Exec(ctx, "DELETE FROM people WHERE clerk_user_id = 'user_links'"); err != nil {
			t.Error(err)
		}
	})
}

func TestFetchesTheBoardsOnlyALinkNamesAfterTheSettingsOwn(t *testing.T) {
	paste(t, "lever", "quillfeather")
	s := schedule(t, "ottermere", holding(encryptedDatabaseURL(t)))
	if err := s.handle(context.Background()); err != nil {
		t.Fatalf("%v; log:\n%s", err, &s.logs)
	}
	want := []string{"ottermere succeeded", "quillfeather succeeded"}
	if got := recorded(t); !slices.Equal(got, want) {
		t.Errorf("recorded %q, want %q", got, want)
	}
}

func TestAFailedBoardFailsTheInvocationAndTheOthersAreStillFetched(t *testing.T) {
	s := schedule(t, "larkspur,ottermere", holding(encryptedDatabaseURL(t)))
	err := s.handle(context.Background())
	if !errors.Is(err, fetch.ErrBoardFailed) {
		t.Errorf("error %v, want %v", err, fetch.ErrBoardFailed)
	}
	if got := recorded(t); !slices.Equal(got, []string{"larkspur failed status", "ottermere succeeded"}) {
		t.Errorf("recorded %q", got)
	}
}

func TestTheBoardInHandIsRecordedAsInterruptedBeforeTheFunctionsDeadline(t *testing.T) {
	s := schedule(t, "stillwater", holding(encryptedDatabaseURL(t)))
	ctx, cancel := context.WithTimeout(context.Background(), timeToStop+time.Second)
	defer cancel()
	err := s.handle(ctx)
	if ctx.Err() != nil {
		t.Fatal("the run outlasted the function's deadline")
	}
	if !errors.Is(err, fetch.ErrBoardFailed) {
		t.Errorf("error %v, want %v", err, fetch.ErrBoardFailed)
	}
	if got := recorded(t); !slices.Equal(got, []string{"stillwater failed interrupted"}) {
		t.Errorf("recorded %q", got)
	}
}

func TestAFailedReadIsTriedAgainByTheNextRun(t *testing.T) {
	refused := errors.New("no answer")
	s := schedule(t, "ottermere", func() (string, error) { return "", refused }, holding(encryptedDatabaseURL(t)))
	if err := s.handle(context.Background()); !errors.Is(err, refused) {
		t.Fatalf("error %v, want %v", err, refused)
	}
	if err := s.handle(context.Background()); err != nil {
		t.Fatal(err)
	}
	recorded(t)
}

func TestRefusesToRunWithoutADatabaseItMayUse(t *testing.T) {
	cases := map[string]string{
		"no encryption": "postgresql://fetcher:s3cret@db.example.com/jobs",
		"no answer":     "postgresql://fetcher:s3cret@127.0.0.1:1/jobs?sslmode=require",
	}
	for name, address := range cases {
		t.Run(name, func(t *testing.T) {
			s := schedule(t, "ottermere", holding(address))
			err := s.handle(context.Background())
			if err == nil || errors.Is(err, fetch.ErrBoardFailed) {
				t.Fatalf("error %v, want a refusal before any board", err)
			}
			everything := err.Error() + s.logs.String()
			if !strings.Contains(everything, parameterName) {
				t.Errorf("%q does not name the parameter", everything)
			}
			for _, private := range []string{"s3cret", "db.example.com", "127.0.0.1"} {
				if strings.Contains(everything, private) {
					t.Errorf("%q repeats %q from the address", everything, private)
				}
			}
		})
	}
}

func TestRefusesToRunWithoutTheParametersName(t *testing.T) {
	s := schedule(t, "ottermere", holding("never read"))
	s.getenv = func(string) string { return "" }
	err := s.handle(context.Background())
	if err == nil || !strings.Contains(err.Error(), "DATABASE_URL_PARAMETER is required") {
		t.Errorf("error %v", err)
	}
	if len(s.reads) != 0 {
		t.Error("asked for a parameter with no name")
	}
}
