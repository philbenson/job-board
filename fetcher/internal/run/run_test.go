package run

import (
	"bytes"
	"context"
	"fmt"
	"log/slog"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"reflect"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/jackc/pgx/v5"

	"github.com/philbenson/job-board/fetcher/internal/greenhouse"
	"github.com/philbenson/job-board/fetcher/internal/store"
	"github.com/philbenson/job-board/fetcher/internal/testdb"
)

func TestMain(m *testing.M) {
	testdb.Main(m)
}

var fixture = func() []byte {
	body, err := os.ReadFile("../greenhouse/testdata/board.json")
	if err != nil {
		panic(err)
	}
	return body
}()

// feeds answers each board's request with its own handler; a board with none is a 404.
type feeds map[string]http.HandlerFunc

func (f feeds) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	board := strings.TrimSuffix(strings.TrimPrefix(r.URL.Path, "/v1/boards/"), "/jobs")
	if handler, ok := f[board]; ok {
		handler(w, r)
		return
	}
	http.NotFound(w, r)
}

func answer(body []byte) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) { _, _ = w.Write(body) }
}

// harness is a Runner wired to a stand-in for Greenhouse and the test database,
// with its log captured. The postings, all that refers to them and the record of
// runs are emptied when the test ends.
type harness struct {
	runner *Runner
	client greenhouse.Client
	feeds  feeds
	log    *bytes.Buffer
	conn   *pgx.Conn
}

func newHarness(t *testing.T) *harness {
	t.Helper()
	ctx := context.Background()
	s, err := store.Connect(ctx, testdb.URL())
	if err != nil {
		t.Fatal(err)
	}
	conn := testdb.Connect(t)
	h := &harness{feeds: feeds{}, log: &bytes.Buffer{}, conn: conn}
	server := httptest.NewServer(h.feeds)
	h.client = greenhouse.Client{BaseURL: server.URL}
	h.runner = &Runner{
		Store: s,
		Log:   slog.New(slog.NewTextHandler(h.log, nil)),
	}
	t.Cleanup(func() {
		server.Close()
		testdb.EmptyTables(t, conn)
		_ = s.Close(ctx)
	})
	return h
}

// greenhouse is these Greenhouse boards, read from the stand-in.
func (h *harness) greenhouse(boards ...string) Source {
	return Source{Name: greenhouse.Source, Feed: h.client, Lists: store.EveryOpen, Boards: boards}
}

// useStore replaces the runner's store with one connected to databaseURL.
func (h *harness) useStore(t *testing.T, databaseURL string) {
	t.Helper()
	ctx := context.Background()
	s, err := store.Connect(ctx, databaseURL)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = s.Close(ctx) })
	h.runner.Store = s
}

// withParameter adds a query parameter to a database URL; pgx passes one it
// does not know to the server as a setting for the session.
func withParameter(t *testing.T, databaseURL, key, value string) string {
	t.Helper()
	parsed, err := url.Parse(databaseURL)
	if err != nil {
		t.Fatal(err)
	}
	query := parsed.Query()
	query.Set(key, value)
	parsed.RawQuery = query.Encode()
	return parsed.String()
}

// postings is a board's rows, every column but the id, in a comparable form.
func (h *harness) postings(t *testing.T, board string) []string {
	t.Helper()
	return h.strings(t, `
		SELECT format('%s|%s|%s|%s|%s|%s|%s|%s|%s|%s|%s', external_id, title, company_name, location, url,
		              md5(content_html), first_published_at, source_updated_at, first_seen_at, last_seen_at, closed_at)
		FROM postings WHERE board = $1 ORDER BY external_id`, board)
}

// runs is every fetch_runs row as "board outcome failure seen/new/closed", oldest first.
func (h *harness) runs(t *testing.T) []string {
	t.Helper()
	return h.strings(t, `
		SELECT format('%s %s %s %s/%s/%s', board, outcome, coalesce(failure, '-'),
		              postings_seen, postings_new, postings_closed)
		FROM fetch_runs ORDER BY id`)
}

func (h *harness) strings(t *testing.T, query string, arguments ...any) []string {
	t.Helper()
	rows, err := h.conn.Query(context.Background(), query, arguments...)
	if err != nil {
		t.Fatal(err)
	}
	read, err := pgx.CollectRows(rows, pgx.RowTo[string])
	if err != nil {
		t.Fatal(err)
	}
	return read
}

func TestARunOverTheFixtureStoresItsPostingsAndASucceededRun(t *testing.T) {
	h := newHarness(t)
	h.feeds["ottermere"] = answer(fixture)

	if ok := h.runner.Boards(context.Background(), h.greenhouse("ottermere")); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}

	if got := len(h.postings(t, "ottermere")); got != 3 {
		t.Errorf("stored %d postings, want 3", got)
	}
	if got, want := h.runs(t), []string{"ottermere succeeded - 3/3/0"}; !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q", got, want)
	}
	if line := h.log.String(); !strings.Contains(line, "board=ottermere outcome=succeeded seen=3 new=3 closed=0") {
		t.Errorf("log %q does not report the board", line)
	}
}

func TestAFailedBoardKeepsItsPostingsAndRecordsWhy(t *testing.T) {
	cases := []struct {
		name    string
		answer  http.HandlerFunc
		adjust  func(*testing.T, *harness)
		failure string
		detail  string // what the log line says beside the failure code; never a URL or a server's text
	}{
		{name: "a server error", failure: "status", detail: "http_status=500",
			answer: func(w http.ResponseWriter, r *http.Request) { http.Error(w, "oops", http.StatusInternalServerError) }},
		{name: "malformed JSON", failure: "decode", answer: answer([]byte(`{"jobs": [`))},
		{name: "an invalid posting", failure: "invalid-posting", detail: "posting=1 check=title",
			answer: answer([]byte(`{"jobs": [{"id": 1, "title": " ", "absolute_url": "https://jobs.example.com/1", "updated_at": "2026-11-01T00:00:00Z"}]}`))},
		{name: "a posting whose id is refused", failure: "invalid-posting", detail: "position=1 check=id",
			answer: answer([]byte(`{"jobs": [{"id": -1}]}`))},
		{name: "a body over the cap", failure: "too-large", answer: answer(fixture),
			adjust: func(t *testing.T, h *harness) { h.client.MaxBodyBytes = int64(len(fixture)) - 1 }},
		{name: "a server that never answers", failure: "request", detail: "timed_out=true",
			answer: func(w http.ResponseWriter, r *http.Request) { <-r.Context().Done() },
			adjust: func(t *testing.T, h *harness) { h.client.Timeout = 50 * time.Millisecond }},
		{name: "a server that hangs up", failure: "request", detail: "timed_out=false",
			answer: func(w http.ResponseWriter, r *http.Request) { panic(http.ErrAbortHandler) }},
		{name: "a row the write cannot lock in time", failure: "database", detail: "condition=55P03",
			answer: answer(fixture),
			adjust: func(t *testing.T, h *harness) {
				h.useStore(t, withParameter(t, testdb.URL(), "lock_timeout", "100"))
				holdRow(t, "1001")
			}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			h := newHarness(t)
			h.feeds["ottermere"] = answer(fixture)
			h.runner.Boards(context.Background(), h.greenhouse("ottermere"))
			before := h.postings(t, "ottermere")

			h.feeds["ottermere"] = c.answer
			if c.adjust != nil {
				c.adjust(t, h)
			}
			if ok := h.runner.Boards(context.Background(), h.greenhouse("ottermere")); ok {
				t.Error("Boards reported success")
			}

			if after := h.postings(t, "ottermere"); !reflect.DeepEqual(after, before) {
				t.Errorf("the failed run changed the postings:\n got %q\nwant %q", after, before)
			}
			want := []string{"ottermere succeeded - 3/3/0", "ottermere failed " + c.failure + " 0/0/0"}
			if got := h.runs(t); !reflect.DeepEqual(got, want) {
				t.Errorf("runs %q, want %q", got, want)
			}
			report := strings.TrimSpace("board=ottermere outcome=failed failure=" + c.failure + " " + c.detail)
			if line := h.log.String(); !strings.Contains(line, report+"\n") {
				t.Errorf("log %q does not say %q", line, report)
			}
		})
	}
}

func TestABoardWithNoPostingsIsRecordedAsEmptyAndClosesWhatItNoLongerLists(t *testing.T) {
	h := newHarness(t)
	h.feeds["ottermere"] = answer(fixture)
	h.runner.Boards(context.Background(), h.greenhouse("ottermere"))

	h.feeds["ottermere"] = answer([]byte(`{"jobs": []}`))
	if ok := h.runner.Boards(context.Background(), h.greenhouse("ottermere")); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}

	want := []string{"ottermere succeeded - 3/3/0", "ottermere empty - 0/0/3"}
	if got := h.runs(t); !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q", got, want)
	}
	if open := h.strings(t, "SELECT external_id FROM postings WHERE closed_at IS NULL"); len(open) != 0 {
		t.Errorf("postings %q are still open", open)
	}
	if line := h.log.String(); !strings.Contains(line, `level=WARN msg="board fetched" source=greenhouse board=ottermere outcome=empty seen=0 new=0 closed=3`) {
		t.Errorf("log %q does not warn of the empty board", line)
	}
}

func TestAPostingWithANULCharacterIsStoredWithoutIt(t *testing.T) {
	h := newHarness(t)
	// PostgreSQL refuses the NUL character in text; the feed's decoding strips it.
	h.feeds["ottermere"] = answer([]byte(`{"jobs": [{"id": 1, "title": "Engineer\u0000", "absolute_url": "https://jobs.example.com/1", "content": "&lt;p&gt;Hi\u0000&lt;/p&gt;", "updated_at": "2026-11-01T00:00:00Z"}]}`))

	if ok := h.runner.Boards(context.Background(), h.greenhouse("ottermere")); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}

	if got, want := h.runs(t), []string{"ottermere succeeded - 1/1/0"}; !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q", got, want)
	}
	if got := h.strings(t, "SELECT title || '|' || content_html FROM postings"); !reflect.DeepEqual(got, []string{"Engineer|<p>Hi</p>"}) {
		t.Errorf("stored %q, want the text without the NUL character", got)
	}
}

func TestOneBoardFailingNeverStopsAnother(t *testing.T) {
	h := newHarness(t)
	h.feeds["larkspur"] = func(w http.ResponseWriter, r *http.Request) { http.Error(w, "oops", http.StatusBadGateway) }
	h.feeds["ottermere"] = answer(fixture)

	if ok := h.runner.Boards(context.Background(), h.greenhouse("larkspur", "ottermere")); ok {
		t.Error("Boards reported success")
	}

	if got := len(h.postings(t, "ottermere")); got != 3 {
		t.Errorf("stored %d postings for the working board, want 3", got)
	}
	want := []string{"larkspur failed status 0/0/0", "ottermere succeeded - 3/3/0"}
	if got := h.runs(t); !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q", got, want)
	}
}

func TestASourceThatAnswersTooManyRequestsTwiceInARowIsAskedForNothingMoreInThatRun(t *testing.T) {
	h := withForms(t)
	var asked []string
	for _, board := range []string{"larkspur", "stillwater"} {
		h.feeds[board] = func(w http.ResponseWriter, _ *http.Request) {
			asked = append(asked, board)
			http.Error(w, "slow down", http.StatusTooManyRequests)
		}
	}
	for _, board := range []string{"ottermere", "quillfeather", "bramblewick"} {
		h.feeds[board] = func(w http.ResponseWriter, r *http.Request) {
			asked = append(asked, board)
			answer(fixture)(w, r)
		}
	}
	h.paste(t, "bramblewick", 5, false)
	h.open(t, greenhouse.Source, 1)
	forms := &reader{answer: shortForm}
	refusing := h.greenhouse("larkspur", "stillwater", "ottermere")
	refusing.Forms = forms
	other := h.greenhouse("quillfeather")
	other.Name = "lever"

	if ok := h.runner.Boards(context.Background(), refusing, other); ok {
		t.Error("Boards reported success though a board of the settings was refused")
	}

	if want := []string{"larkspur", "stillwater", "quillfeather"}; !reflect.DeepEqual(asked, want) {
		t.Errorf("asked for %q, want %q", asked, want)
	}
	if len(forms.asked) != 0 {
		t.Errorf("asked for the forms of %q of a source that had said it was asked too much", forms.asked)
	}
	want := []string{"larkspur failed status 0/0/0", "stillwater failed status 0/0/0", "quillfeather succeeded - 3/3/0"}
	if got := h.runs(t); !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q", got, want)
	}
	for _, board := range []string{"ottermere", "bramblewick"} {
		h.expectLog(t, `level=WARN msg="board not fetched" source=greenhouse board=`+board+" outcome=skipped reason=too-many-requests")
	}

	asked = nil
	h.runner.Boards(context.Background(), h.greenhouse("ottermere"))
	if want := []string{"ottermere", "bramblewick"}; !reflect.DeepEqual(asked, want) {
		t.Errorf("the next run asked for %q, want %q", asked, want)
	}
}

func TestASourceWhoseBoardsAllTimeOutIsAskedThreeTimesInARun(t *testing.T) {
	h := withForms(t)
	h.client.Timeout = 50 * time.Millisecond
	linked := []string{"larkspur", "stillwater", "quillfeather", "bramblewick", "saltmarsh"}
	for at, board := range linked {
		h.feeds[board] = neverAnswers
		h.paste(t, board, 50-at, false)
	}
	h.feeds["ottermere"] = answer(fixture)
	h.open(t, greenhouse.Source, 1)
	forms := &reader{answer: shortForm}
	silent, other := h.greenhouse(), h.greenhouse("ottermere")
	silent.Forms = forms
	other.Name = "lever"

	if ok := h.runner.Boards(context.Background(), silent, other); !ok {
		t.Errorf("Boards reported a failure for boards that only links name:\n%s", h.log)
	}

	if got, want := h.boardsRead(t), []string{"ottermere", "bramblewick", "larkspur", "quillfeather"}; !slices.Equal(got, want) {
		t.Errorf("asked for %q, want %q", got, want)
	}
	if len(forms.asked) != 0 {
		t.Errorf("asked for the forms of %q of a source that had stopped answering", forms.asked)
	}
	for _, board := range []string{"saltmarsh", "stillwater"} {
		h.expectLog(t, `level=WARN msg="board not fetched" source=greenhouse board=`+board+" outcome=skipped reason=not-answering")
	}

	h.client.Timeout = 0
	for _, board := range linked {
		h.feeds[board] = answer(fixture)
	}
	h.runner.Boards(context.Background(), h.greenhouse())
	want := []string{"saltmarsh", "stillwater", "bramblewick", "larkspur", "quillfeather"}
	if got := h.boardsRead(t)[4:]; !slices.Equal(got, want) {
		t.Errorf("the next run asked for %q, want %q", got, want)
	}
}

func TestOnlyThreeTimeoutsInARowEndASource(t *testing.T) {
	read := answer(fixture)
	refused := func(w http.ResponseWriter, _ *http.Request) { http.Error(w, "slow down", http.StatusTooManyRequests) }
	hangsUp := func(http.ResponseWriter, *http.Request) { panic(http.ErrAbortHandler) }
	cases := []struct {
		name     string
		settings []http.HandlerFunc // what each board of the settings answers, in order
		goesOn   bool               // to the board a link names
	}{
		{"two in a row", []http.HandlerFunc{neverAnswers, neverAnswers}, true},
		{"three with a board read between them", []http.HandlerFunc{neverAnswers, neverAnswers, read, neverAnswers}, true},
		{"three with a board not found between them", []http.HandlerFunc{neverAnswers, neverAnswers, http.NotFound, neverAnswers}, true},
		{"three with a refusal between them", []http.HandlerFunc{neverAnswers, neverAnswers, refused, neverAnswers}, true},
		{"three that hang up at once", []http.HandlerFunc{hangsUp, hangsUp, hangsUp}, true},
		{"three with one that hangs up between them", []http.HandlerFunc{neverAnswers, neverAnswers, hangsUp, neverAnswers}, false},
		{"two refusals with a timeout between them", []http.HandlerFunc{refused, neverAnswers, refused}, false},
		{"three in a row", []http.HandlerFunc{read, neverAnswers, neverAnswers, neverAnswers}, false},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			h := newHarness(t)
			h.client.Timeout = 200 * time.Millisecond
			var boards []string
			for at, handler := range c.settings {
				boards = append(boards, fmt.Sprintf("board%d", at))
				h.feeds[boards[at]] = handler
			}
			want := slices.Clone(boards)
			h.feeds["bramblewick"] = read
			h.paste(t, "bramblewick", 5, false)
			if c.goesOn {
				want = append(want, "bramblewick")
			}

			h.runner.Boards(context.Background(), h.greenhouse(boards...))

			if got := h.boardsRead(t); !slices.Equal(got, want) {
				t.Errorf("asked for %q, want %q", got, want)
			}
		})
	}
}

// neverAnswers holds a request until the one who asked gives up.
func neverAnswers(_ http.ResponseWriter, r *http.Request) { <-r.Context().Done() }

func TestOnlyTwoRefusalsInARowForTooManyRequestsEndASource(t *testing.T) {
	refused := func(w http.ResponseWriter, _ *http.Request) { http.Error(w, "slow down", http.StatusTooManyRequests) }
	missing := http.NotFound
	cutOff := func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Content-Length", "10") // and then nothing, so the answer never comes whole
	}
	read := answer(fixture)
	cases := []struct {
		name     string
		settings []http.HandlerFunc // what each board of the settings answers, in order
		goesOn   bool               // to the board a link names and to the forms
	}{
		{"one board that is always refused", []http.HandlerFunc{refused, read}, true},
		{"the last board of the settings", []http.HandlerFunc{read, refused}, true},
		{"two with a board read between them", []http.HandlerFunc{refused, read, refused}, true},
		{"two with another failure between them", []http.HandlerFunc{refused, missing, refused}, true},
		{"two with no answer between them", []http.HandlerFunc{refused, cutOff, refused}, false},
		{"two in a row", []http.HandlerFunc{read, refused, refused}, false},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			h := withForms(t)
			var boards []string
			for at, handler := range c.settings {
				boards = append(boards, fmt.Sprintf("board%d", at))
				h.feeds[boards[at]] = handler
			}
			want := slices.Clone(boards)
			h.feeds["bramblewick"] = read
			h.paste(t, "bramblewick", 5, false)
			if c.goesOn {
				want = append(want, "bramblewick")
			}
			h.open(t, greenhouse.Source, 1)
			forms := &reader{answer: shortForm}
			source := h.greenhouse(boards...)
			source.Forms = forms

			h.runner.Boards(context.Background(), source)

			if got := h.boardsRead(t); !slices.Equal(got, want) {
				t.Errorf("asked for %q, want %q", got, want)
			}
			if askedForForms := len(forms.asked) > 0; askedForForms != c.goesOn {
				t.Errorf("asked for forms: %t, want %t", askedForForms, c.goesOn)
			}
		})
	}
}

func TestAnInterruptedRunRecordsTheBoardItWasOnAndStartsNoOther(t *testing.T) {
	h := newHarness(t)
	ctx, interrupt := context.WithCancel(context.Background())
	defer interrupt()
	h.feeds["larkspur"] = func(w http.ResponseWriter, r *http.Request) {
		interrupt() // as SIGINT would, while the board is being fetched
		<-r.Context().Done()
	}
	h.feeds["ottermere"] = answer(fixture)

	if ok := h.runner.Boards(ctx, h.greenhouse("larkspur", "ottermere")); ok {
		t.Error("Boards reported success")
	}

	if got, want := h.runs(t), []string{"larkspur failed interrupted 0/0/0"}; !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q", got, want)
	}
	if got := len(h.postings(t, "ottermere")); got != 0 {
		t.Errorf("stored %d postings for a board after the interrupt", got)
	}
	if line := h.log.String(); !strings.Contains(line, "board=ottermere outcome=skipped reason=interrupted") {
		t.Errorf("log %q does not report the skipped board", line)
	}
}

func TestADroppedConnectionFailsOnlyTheBoardInHand(t *testing.T) {
	h := newHarness(t)
	h.feeds["larkspur"] = func(w http.ResponseWriter, r *http.Request) {
		// As a database restart would, end every other session while the board is being fetched.
		_, err := h.conn.Exec(r.Context(), `
			SELECT pg_terminate_backend(pid, 5000) FROM pg_stat_activity
			WHERE datname = current_database() AND pid <> pg_backend_pid()`)
		if err != nil {
			t.Error(err)
		}
		_, _ = w.Write(fixture)
	}
	h.feeds["ottermere"] = answer(fixture)

	if ok := h.runner.Boards(context.Background(), h.greenhouse("larkspur", "ottermere")); ok {
		t.Error("Boards reported success")
	}

	want := []string{"larkspur failed database 0/0/0", "ottermere succeeded - 3/3/0"}
	if got := h.runs(t); !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q; log:\n%s", got, want, h.log)
	}
	if got := len(h.postings(t, "larkspur")); got != 0 {
		t.Errorf("stored %d postings for the board whose connection dropped, want 0", got)
	}
	if got := len(h.postings(t, "ottermere")); got != 3 {
		t.Errorf("stored %d postings for the next board, want 3", got)
	}
}

func TestAnInterruptDuringTheWriteRollsItBackAndRecordsIt(t *testing.T) {
	h := newHarness(t)
	h.feeds["ottermere"] = answer(fixture)
	h.runner.Boards(context.Background(), h.greenhouse("ottermere"))
	before := h.postings(t, "ottermere")
	holder := holdRow(t, "1001") // so the next write waits inside its transaction

	ctx, interrupt := context.WithCancel(context.Background())
	defer interrupt()
	waited := make(chan struct{})
	go func() {
		defer close(waited)
		interruptOnceWaiting(t, holder, interrupt)
	}()
	ok := h.runner.Boards(ctx, h.greenhouse("ottermere"))
	<-waited

	if ok {
		t.Error("Boards reported success")
	}
	want := []string{"ottermere succeeded - 3/3/0", "ottermere failed interrupted 0/0/0"}
	if got := h.runs(t); !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q; log:\n%s", got, want, h.log)
	}
	if after := h.postings(t, "ottermere"); !reflect.DeepEqual(after, before) {
		t.Errorf("the interrupted write changed the postings:\n got %q\nwant %q", after, before)
	}
}

// holdRow locks one posting's row from a connection of its own until the test
// ends, so any write that touches it waits. It returns the server's number for
// that connection.
func holdRow(t *testing.T, externalID string) uint32 {
	t.Helper()
	ctx := context.Background()
	holder, err := pgx.Connect(ctx, testdb.URL())
	if err != nil {
		t.Fatal(err)
	}
	tx, err := holder.Begin(ctx)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := tx.Exec(ctx, "SELECT 1 FROM postings WHERE external_id = $1 FOR UPDATE", externalID); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		_ = tx.Rollback(ctx)
		_ = holder.Close(ctx)
	})
	return holder.PgConn().PID()
}

// interruptOnceWaiting calls interrupt as soon as a session is waiting for a
// lock that this holder has, as SIGINT would during a write.
func interruptOnceWaiting(t *testing.T, holder uint32, interrupt context.CancelFunc) {
	ctx := context.Background()
	watcher, err := pgx.Connect(ctx, testdb.URL())
	if err != nil {
		t.Error(err)
		interrupt()
		return
	}
	defer watcher.Close(ctx)
	for deadline := time.Now().Add(10 * time.Second); time.Now().Before(deadline); time.Sleep(10 * time.Millisecond) {
		var waiting int
		err := watcher.QueryRow(ctx, `
			SELECT count(*) FROM pg_stat_activity
			WHERE $1::integer = ANY (pg_blocking_pids(pid))`, holder).Scan(&waiting)
		if err != nil {
			t.Error(err)
			break
		}
		if waiting > 0 {
			interrupt()
			return
		}
	}
	t.Error("no write waited for the held row")
	interrupt()
}

func TestALockTheRunDidNotHoldAtItsReleaseFailsTheRun(t *testing.T) {
	for _, lock := range []struct{ written, line string }{
		{"fetch_runs", `level=ERROR msg="lock not held at its release" source=greenhouse board=ottermere`},
		{"posting_forms", `level=ERROR msg="lock not held at its release" lock=forms`},
	} {
		t.Run(lock.written, func(t *testing.T) {
			h := withForms(t)
			h.feeds["ottermere"] = answer(fixture)
			h.loseLocksWhenWriting(t, lock.written)
			source := h.greenhouse("ottermere")
			source.Forms = &reader{answer: shortForm}

			if ok := h.runner.Boards(context.Background(), source); ok {
				t.Error("Boards reported success")
			}

			if got := len(h.forms(t)); got != 3 {
				t.Errorf("read %d forms, want all 3: the run goes on", got)
			}
			if log := h.log.String(); strings.Count(log, "level=ERROR") != 1 || !strings.Contains(log, lock.line) {
				t.Errorf("log does not hold %q as its one error:\n%s", lock.line, log)
			}
		})
	}
}

// loseLocksWhenWriting has whichever session writes a row of the table let go of
// its locks, which leaves the run as a pooler does that sends its statements to
// several sessions.
func (h *harness) loseLocksWhenWriting(t *testing.T, table string) {
	t.Helper()
	ctx := context.Background()
	if _, err := h.conn.Exec(ctx, `
		CREATE FUNCTION lose_locks() RETURNS trigger LANGUAGE plpgsql AS
		$$ BEGIN PERFORM pg_advisory_unlock_all(); RETURN NULL; END $$;
		CREATE TRIGGER lose_locks AFTER INSERT ON `+table+` EXECUTE FUNCTION lose_locks()`); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if _, err := h.conn.Exec(ctx, "DROP FUNCTION lose_locks CASCADE"); err != nil {
			t.Error(err)
		}
	})
}

func TestABoardAnotherRunIsFetchingIsRecordedAsLockedAndNotFetched(t *testing.T) {
	h := newHarness(t)
	ctx := context.Background()
	other, err := store.Connect(ctx, testdb.URL())
	if err != nil {
		t.Fatal(err)
	}
	defer other.Close(ctx)
	if _, err := other.LockBoard(ctx, greenhouse.Source, "larkspur"); err != nil {
		t.Fatal(err)
	}
	requests := 0
	h.feeds["larkspur"] = func(w http.ResponseWriter, r *http.Request) {
		requests++
		_, _ = w.Write(fixture)
	}
	h.feeds["ottermere"] = answer(fixture)

	if ok := h.runner.Boards(ctx, h.greenhouse("larkspur", "ottermere")); ok {
		t.Error("Boards reported success")
	}

	if requests != 0 {
		t.Errorf("the locked board was fetched %d times, want 0", requests)
	}
	want := []string{"larkspur failed locked 0/0/0", "ottermere succeeded - 3/3/0"}
	if got := h.runs(t); !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q; log:\n%s", got, want, h.log)
	}
	if line := h.log.String(); !strings.Contains(line, `level=WARN msg="board fetched" source=greenhouse board=larkspur outcome=failed failure=locked`) {
		t.Errorf("log %q does not warn of the locked board", line)
	}
}
