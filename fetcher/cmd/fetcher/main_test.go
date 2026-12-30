package main

import (
	"bytes"
	"context"
	"fmt"
	"net"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"slices"
	"strings"
	"testing"

	"github.com/philbenson/job-board/fetcher/internal/ashby"
	"github.com/philbenson/job-board/fetcher/internal/greenhouse"
	"github.com/philbenson/job-board/fetcher/internal/jobicy"
	"github.com/philbenson/job-board/fetcher/internal/lever"
	"github.com/philbenson/job-board/fetcher/internal/settings"
	"github.com/philbenson/job-board/fetcher/internal/sources"
	"github.com/philbenson/job-board/fetcher/internal/testdb"
)

func TestMain(m *testing.M) {
	testdb.Main(m)
}

// feeds serves each source's fixture for every board but "larkspur", which
// answers 502, and one form for every Greenhouse job. One address stands in for all four, since their paths differ.
// Jobicy has no boards: its last page answers when the places asked for are the
// two its test names, and 400 does otherwise, as Jobicy does for one it lacks.
// Asked about jobs by id, it says each is still open.
func feeds(t *testing.T) sources.Clients {
	t.Helper()
	fixture := func(name string) []byte {
		body, err := os.ReadFile("../../internal/" + name)
		if err != nil {
			t.Fatal(err)
		}
		return body
	}
	mux := http.NewServeMux()
	for path, body := range map[string][]byte{
		"/v1/boards/{board}/jobs":        fixture("greenhouse/testdata/board.json"),
		"/v0/postings/{board}":           fixture("lever/testdata/board.json"),
		"/posting-api/job-board/{board}": fixture("ashby/testdata/board.json"),
	} {
		mux.HandleFunc(path, func(w http.ResponseWriter, r *http.Request) {
			if r.PathValue("board") == "larkspur" {
				http.Error(w, "oops", http.StatusBadGateway)
				return
			}
			_, _ = w.Write(body)
		})
	}
	form := fixture("greenhouse/testdata/form.json")
	mux.HandleFunc("/v1/boards/{board}/jobs/{id}", func(w http.ResponseWriter, _ *http.Request) { _, _ = w.Write(form) })
	jobs := fixture("jobicy/testdata/second-page.json")
	mux.HandleFunc("/api/jobs", func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Query().Get("geo") != "usa,canada" {
			http.Error(w, "oops", http.StatusBadRequest)
			return
		}
		_, _ = w.Write(jobs)
	})
	mux.HandleFunc("/api/jobs/status", func(w http.ResponseWriter, r *http.Request) {
		var open []string
		for id := range strings.SplitSeq(r.URL.Query().Get("ids"), ",") {
			open = append(open, fmt.Sprintf(`{"id": %s, "status": "active"}`, id))
		}
		fmt.Fprintf(w, `{"success": true, "jobs": [%s]}`, strings.Join(open, ","))
	})
	server := httptest.NewServer(mux)
	t.Cleanup(server.Close)
	conn := testdb.Connect(t)
	t.Cleanup(func() { testdb.EmptyTables(t, conn) })
	return sources.Clients{
		Greenhouse: greenhouse.Client{BaseURL: server.URL},
		Lever:      lever.Client{BaseURL: server.URL},
		Ashby:      ashby.Client{BaseURL: server.URL},
		Jobicy:     jobicy.Client{BaseURL: server.URL},
	}
}

func environment(values map[string]string) func(string) string {
	return func(key string) string { return values[key] }
}

func TestExitsZeroWhenEveryBoardSucceeds(t *testing.T) {
	var stderr bytes.Buffer
	code := execute(context.Background(), environment(map[string]string{
		"DATABASE_URL": testdb.URL(), "GREENHOUSE_BOARDS": "ottermere,quillfeather",
	}), &stderr, feeds(t))
	if code != 0 {
		t.Errorf("exit code %d, want 0; standard error:\n%s", code, &stderr)
	}
}

func TestExitsOneWhenAnyBoardFails(t *testing.T) {
	var stderr bytes.Buffer
	code := execute(context.Background(), environment(map[string]string{
		"DATABASE_URL": testdb.URL(), "GREENHOUSE_BOARDS": "larkspur,ottermere",
	}), &stderr, feeds(t))
	if code != 1 {
		t.Errorf("exit code %d, want 1; standard error:\n%s", code, &stderr)
	}
}

func TestReadsEverySourceInAFixedOrderWhenOneFails(t *testing.T) {
	var stderr bytes.Buffer
	code := execute(context.Background(), environment(map[string]string{
		"DATABASE_URL": testdb.URL(), "ASHBY_BOARDS": "quillfeather", "LEVER_BOARDS": "larkspur,ferry", "GREENHOUSE_BOARDS": "ottermere",
		"JOBICY_GEO": "usa,canada",
	}), &stderr, feeds(t))
	if code != 1 {
		t.Errorf("exit code %d, want 1", code)
	}

	var reported []string
	for line := range strings.Lines(stderr.String()) {
		if _, report, found := strings.Cut(strings.TrimSpace(line), `msg="board fetched" `); found {
			reported = append(reported, report)
		}
	}
	want := []string{
		"source=greenhouse board=ottermere outcome=succeeded seen=3 new=3 closed=0",
		"source=lever board=larkspur outcome=failed failure=status http_status=502",
		"source=lever board=ferry outcome=succeeded seen=2 new=2 closed=0",
		"source=ashby board=quillfeather outcome=succeeded seen=2 new=2 closed=0",
		"source=jobicy board=jobicy outcome=succeeded seen=2 new=2 closed=0",
	}
	if !slices.Equal(reported, want) {
		t.Errorf("reported:\n%s\nwant:\n%s", strings.Join(reported, "\n"), strings.Join(want, "\n"))
	}
}

// Only sources that publish their application forms are asked for them, and
// internal/sources says which: with none there, this has nothing to check.
func TestReadsTheFormsOfTheSourcesThatPublishThemAfterTheBoards(t *testing.T) {
	clients := feeds(t)
	var publish []string
	for _, source := range clients.Configured(settings.Settings{}) {
		if source.Forms != nil {
			publish = append(publish, source.Name)
		}
	}
	if len(publish) == 0 {
		t.Skip("no source has a reader of forms")
	}
	var stderr bytes.Buffer
	code := execute(context.Background(), environment(map[string]string{
		"DATABASE_URL": testdb.URL(), "GREENHOUSE_BOARDS": "ottermere", "LEVER_BOARDS": "ferry", "ASHBY_BOARDS": "quillfeather",
	}), &stderr, clients)

	lines := strings.Split(strings.TrimSpace(stderr.String()), "\n")
	last := lines[len(lines)-1]
	if code != 0 || !slices.Equal(publish, []string{"greenhouse"}) ||
		!strings.HasSuffix(last, `msg="forms read" source=greenhouse read=3 unknown=0 failed=0 left=0`) {
		t.Errorf("exit code %d with forms read from %q, want 0 and greenhouse's three forms read last; standard error:\n%s",
			code, publish, &stderr)
	}
}

func TestASecondRunWithinTheHourLeavesJobicyAloneAndExitsZero(t *testing.T) {
	places := environment(map[string]string{"DATABASE_URL": testdb.URL(), "JOBICY_GEO": "usa,canada"})
	clients := feeds(t)
	var first, second bytes.Buffer
	if code := execute(context.Background(), places, &first, clients); code != 0 {
		t.Fatalf("exit code %d, want 0; standard error:\n%s", code, &first)
	}

	code := execute(context.Background(), places, &second, clients)

	if code != 0 || !strings.Contains(second.String(), "source=jobicy board=jobicy outcome=skipped reason=too-soon") {
		t.Errorf("exit code %d, want 0 and Jobicy skipped; standard error:\n%s", code, &second)
	}
}

// Declared as a feed of every open job, Jobicy would have each job older than
// its week closed at the next run, with nobody told.
func TestAJobJobicyNoLongerListsStaysOpenWhileJobicySaysItIs(t *testing.T) {
	clients := feeds(t) // which empties the tables when the test ends
	ctx := context.Background()
	conn := testdb.Connect(t)
	if _, err := conn.Exec(ctx, `
		INSERT INTO postings (source, board, external_id, title, url, first_seen_at, last_seen_at)
		VALUES ('jobicy', 'jobicy', '4001', 'Lock Keeper', 'https://jobicy.example.com/jobs/4001',
		        now() - interval '9 days', now() - interval '1 day')`); err != nil {
		t.Fatal(err)
	}

	var stderr bytes.Buffer
	code := execute(ctx, environment(map[string]string{
		"DATABASE_URL": testdb.URL(), "JOBICY_GEO": "usa,canada",
	}), &stderr, clients)

	want := "source=jobicy board=jobicy outcome=succeeded seen=3 new=2 closed=0" // the two it lists, and 4001
	if code != 0 || !strings.Contains(stderr.String(), want) {
		t.Errorf("exit code %d, want 0 and %q; standard error:\n%s", code, want, &stderr)
	}
}

func TestReadsTheBoardsOnlyALinkNamesAfterTheSettingsOwn(t *testing.T) {
	testdb.Paste(t, testdb.Connect(t), testdb.Link{Source: "lever", Board: "ferry"}) // a source the settings name no board on
	var stderr bytes.Buffer
	code := execute(context.Background(), environment(map[string]string{
		"DATABASE_URL": testdb.URL(), "ASHBY_BOARDS": "quillfeather",
	}), &stderr, feeds(t))
	if code != 0 {
		t.Errorf("exit code %d, want 0; standard error:\n%s", code, &stderr)
	}
	settingsOwn := strings.Index(stderr.String(), "source=ashby board=quillfeather outcome=succeeded")
	linked := strings.Index(stderr.String(), "source=lever board=ferry outcome=succeeded seen=2 new=2")
	if settingsOwn < 0 || linked < settingsOwn {
		t.Errorf("want quillfeather read, then ferry; standard error:\n%s", &stderr)
	}
}

// The link holds the name as the backend writes it, in small letters for Ashby.
func TestABoardWithADotIsAskedForAndReadOnceUnderTheNameItsLinkHas(t *testing.T) {
	testdb.Paste(t, testdb.Connect(t), testdb.Link{Source: "ashby", Board: "quillfeather.example"})
	clients := feeds(t)
	var asked []string
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		asked = append(asked, r.URL.String())
		http.Error(w, "oops", http.StatusNotFound)
	}))
	defer server.Close()
	clients.Greenhouse.BaseURL, clients.Lever.BaseURL, clients.Ashby.BaseURL = server.URL, server.URL, server.URL

	var stderr bytes.Buffer
	execute(context.Background(), environment(map[string]string{
		"DATABASE_URL":      testdb.URL(),
		"GREENHOUSE_BOARDS": "Ottermere.example",
		"LEVER_BOARDS":      "Ferry.example",
		"ASHBY_BOARDS":      "Quillfeather.example",
	}), &stderr, clients)

	want := []string{
		"/v1/boards/ottermere.example/jobs?content=true",
		"/v0/postings/Ferry.example?mode=json",
		"/posting-api/job-board/quillfeather.example?includeCompensation=true",
	}
	if !slices.Equal(asked, want) {
		t.Errorf("asked for %q, want %q; standard error:\n%s", asked, want, &stderr)
	}
}

func TestExitsZeroWhenABoardOnlyALinkNamesFails(t *testing.T) {
	testdb.Paste(t, testdb.Connect(t), testdb.Link{Source: "greenhouse", Board: "larkspur"})
	var stderr bytes.Buffer
	code := execute(context.Background(), environment(map[string]string{
		"DATABASE_URL": testdb.URL(), "GREENHOUSE_BOARDS": "ottermere",
	}), &stderr, feeds(t))
	if code != 0 {
		t.Errorf("exit code %d, want 0; standard error:\n%s", code, &stderr)
	}
}

func TestExitsTwoWhenTheSettingsAreRefused(t *testing.T) {
	var stderr bytes.Buffer
	code := execute(context.Background(), environment(map[string]string{
		"DATABASE_URL": testdb.URL(), "GREENHOUSE_BOARDS": "Not A Token",
	}), &stderr, feeds(t))
	if code != 2 {
		t.Errorf("exit code %d, want 2", code)
	}
	if !strings.Contains(stderr.String(), "GREENHOUSE_BOARDS") {
		t.Errorf("standard error %q does not name the setting", &stderr)
	}
}

func TestExitsTwoWhenTheDatabaseCannotBeReached(t *testing.T) {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	port := listener.Addr().(*net.TCPAddr).Port
	_ = listener.Close() // nothing listens on the port from here on

	var stderr bytes.Buffer
	code := execute(context.Background(), environment(map[string]string{
		"DATABASE_URL":      fmt.Sprintf("postgresql://job_board:s3cret@127.0.0.1:%d/job_board", port),
		"GREENHOUSE_BOARDS": "ottermere",
	}), &stderr, feeds(t))
	if code != 2 {
		t.Errorf("exit code %d, want 2", code)
	}
	if message := stderr.String(); !strings.Contains(message, "DATABASE_URL") || strings.Contains(message, "s3cret") {
		t.Errorf("standard error %q should name the setting and never its password", message)
	}
}

func TestExitsTwoWhenTheDatabaseIsNotMigrated(t *testing.T) {
	ctx := context.Background()
	conn := testdb.Connect(t)
	// A schema of its own stands in for each database.
	cases := []struct{ name, schema, tables string }{
		{"nobody migrated it", "unmigrated", ""},
		{"it is from before the newest table", "outdated", `
			CREATE TABLE outdated.fetch_runs (LIKE public.fetch_runs);
			CREATE TABLE outdated.postings (LIKE public.postings);
			CREATE TABLE outdated.pasted_links (LIKE public.pasted_links);
			CREATE TABLE outdated.posting_forms (LIKE public.posting_forms);
			CREATE TABLE outdated.left_boards (LIKE public.left_boards)`},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			if _, err := conn.Exec(ctx, "CREATE SCHEMA "+c.schema+";"+c.tables); err != nil {
				t.Fatal(err)
			}
			t.Cleanup(func() {
				if _, err := conn.Exec(ctx, "DROP SCHEMA "+c.schema+" CASCADE"); err != nil {
					t.Error(err)
				}
			})

			var stderr bytes.Buffer
			code := execute(ctx, environment(map[string]string{
				"DATABASE_URL":      withParameter(t, testdb.URL(), "search_path", c.schema),
				"GREENHOUSE_BOARDS": "ottermere",
			}), &stderr, feeds(t))

			if code != 2 {
				t.Errorf("exit code %d, want 2; standard error:\n%s", code, &stderr)
			}
			message := stderr.String()
			if !strings.Contains(message, "not migrated") || !strings.Contains(message, "uv run alembic upgrade head") {
				t.Errorf("standard error %q should say the database is not migrated and how to migrate it", message)
			}
			if strings.Contains(message, "ottermere") {
				t.Errorf("standard error %q names a board, want none tried", message)
			}
		})
	}
}

func TestExitsTwoNamingTheCauseWhenTheServerRefusesTheConnection(t *testing.T) {
	cases := []struct {
		name, databaseURL, cause string
	}{
		{name: "a missing database", cause: "does not exist (PostgreSQL condition 3D000)",
			databaseURL: withDatabase(t, testdb.URL(), "job_board_no_such_database")},
		{name: "a refused password", cause: "refused the user name or password in DATABASE_URL (PostgreSQL condition 28P01)",
			databaseURL: withPassword(t, testdb.URL(), "not-the-password")},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			var stderr bytes.Buffer
			code := execute(context.Background(), environment(map[string]string{
				"DATABASE_URL": c.databaseURL, "GREENHOUSE_BOARDS": "ottermere",
			}), &stderr, feeds(t))

			if code != 2 {
				t.Errorf("exit code %d, want 2", code)
			}
			message := stderr.String()
			if !strings.Contains(message, c.cause) {
				t.Errorf("standard error %q does not name the cause %q", message, c.cause)
			}
			if strings.Contains(message, "docker compose") || strings.Contains(message, "not-the-password") {
				t.Errorf("standard error %q sends a reachable server's refusal to docker, or leaks the password", message)
			}
		})
	}
}

func withParameter(t *testing.T, databaseURL, key, value string) string {
	t.Helper()
	parsed := parse(t, databaseURL)
	query := parsed.Query()
	query.Set(key, value)
	parsed.RawQuery = query.Encode()
	return parsed.String()
}

func withDatabase(t *testing.T, databaseURL, name string) string {
	t.Helper()
	parsed := parse(t, databaseURL)
	parsed.Path = "/" + name
	return parsed.String()
}

func withPassword(t *testing.T, databaseURL, password string) string {
	t.Helper()
	parsed := parse(t, databaseURL)
	parsed.User = url.UserPassword(parsed.User.Username(), password)
	return parsed.String()
}

func parse(t *testing.T, databaseURL string) *url.URL {
	t.Helper()
	parsed, err := url.Parse(databaseURL)
	if err != nil {
		t.Fatal(err)
	}
	return parsed
}
