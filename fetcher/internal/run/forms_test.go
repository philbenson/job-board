package run

import (
	"bytes"
	"context"
	"fmt"
	"net/http"
	"os"
	"reflect"
	"runtime"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/form"
	"github.com/philbenson/job-board/fetcher/internal/store"
	"github.com/philbenson/job-board/fetcher/internal/testdb"
)

var formFixture = func() []byte {
	body, err := os.ReadFile("../greenhouse/testdata/form.json")
	if err != nil {
		panic(err)
	}
	return body
}()

// reader answers for forms without a server, and notes what it was asked and when.
type reader struct {
	answer func(ctx context.Context, id string) (*form.Counts, error)
	asked  []string
	at     []time.Time
}

func (r *reader) Form(ctx context.Context, _, id string) (*form.Counts, error) {
	r.asked = append(r.asked, id)
	r.at = append(r.at, time.Now())
	return r.answer(ctx, id)
}

func shortForm(context.Context, string) (*form.Counts, error) { return &form.Counts{Written: 1}, nil }

func status(code int) error { return &feed.StatusError{Code: code} }

// withForms is a harness that leaves a millisecond between two forms, so that a
// test does not wait as long as a source should.
func withForms(t *testing.T) *harness {
	t.Helper()
	h := newHarness(t)
	h.runner.betweenForms = time.Millisecond
	return h
}

// open adds count open postings of a source: 1, the first due, to count.
func (h *harness) open(t *testing.T, source string, count int) {
	t.Helper()
	if _, err := h.conn.Exec(context.Background(), `
		INSERT INTO postings (source, board, external_id, title, url, source_updated_at, first_seen_at, last_seen_at)
		SELECT $1, 'ottermere', n, 'Otter Counter', 'https://jobs.example.com/' || n, '2026-11-01T12:00:00Z',
		       now() - make_interval(hours => n), now()
		FROM generate_series(1, $2::int) AS n`, source, count); err != nil {
		t.Fatal(err)
	}
}

// forms is each stored form as "external id, whether it was read, written, long".
func (h *harness) forms(t *testing.T) []string {
	t.Helper()
	return h.strings(t, `
		SELECT concat_ws(' ', external_id, CASE WHEN read_for IS NULL THEN 'asked' ELSE 'read' END,
		                 coalesce(written_answers::text, '-'), coalesce(long_answers::text, '-'))
		FROM posting_forms JOIN postings ON postings.id = posting_id ORDER BY source, external_id::bigint`)
}

func (h *harness) expectForms(t *testing.T, want ...string) {
	t.Helper()
	if got := h.forms(t); !slices.Equal(got, want) {
		t.Errorf("forms stored %q, want %q", got, want)
	}
}

func (h *harness) expectLog(t *testing.T, want string) {
	t.Helper()
	if !strings.Contains(h.log.String(), want+"\n") {
		t.Errorf("log does not say %q:\n%s", want, h.log)
	}
}

func TestARunReadsTheFormsOfTheJobsItJustStored(t *testing.T) {
	h := withForms(t)
	h.feeds["ottermere"] = answer(fixture)
	h.feeds["ottermere/jobs/1001"] = answer(formFixture)
	h.feeds["ottermere/jobs/1002"] = answer([]byte(`{"title": "a job whose form the answer leaves out"}`))
	// The job's own request is a 404: it has closed since the board was read.
	source := h.greenhouse("ottermere")
	source.Forms = h.client

	if ok := h.runner.Boards(context.Background(), source); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}

	h.expectForms(t, "1001 read 2 1", "1002 read - -", "1003 read - -")
	h.expectLog(t, `level=INFO msg="forms read" source=greenhouse read=1 unknown=2 failed=0 left=0`)

	h.log.Reset()
	h.runner.Boards(context.Background(), source)
	h.expectLog(t, `level=INFO msg="forms read" source=greenhouse read=0 unknown=0 failed=0 left=0`)
}

func TestFormsComeAfterEveryBoardAndAfterWhatHasExpired(t *testing.T) {
	h := withForms(t)
	h.open(t, "greenhouse", 2)
	if _, err := h.conn.Exec(context.Background(),
		"UPDATE postings SET board = 'larkspur', expires_at = now() WHERE external_id = '2'"); err != nil {
		t.Fatal(err)
	}
	h.feeds["quillfeather"] = answer([]byte(`{"jobs": []}`))
	forms := &reader{answer: shortForm}
	first := h.greenhouse()
	first.Forms = forms
	second := Source{Name: "lever", Feed: h.client, Lists: store.EveryOpen, Boards: []string{"quillfeather"}}

	if ok := h.runner.Boards(context.Background(), first, second); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}

	if !slices.Equal(forms.asked, []string{"1"}) {
		t.Errorf("asked for the forms of %q, want only the posting that is still open", forms.asked)
	}
	log := h.log.String()
	if board, form := strings.Index(log, "board=quillfeather"), strings.Index(log, "forms read"); board < 0 || form < board {
		t.Errorf("the forms were not read after the last board:\n%s", log)
	}
}

func TestAFormThatIsNotAnsweredKeepsWhatWasKnownAndNeverFailsTheRun(t *testing.T) {
	cases := []struct {
		name   string
		answer http.HandlerFunc
		detail string
	}{
		{"a server error", func(w http.ResponseWriter, _ *http.Request) { http.Error(w, "oops", http.StatusBadGateway) },
			"failure=status http_status=502"},
		{"too many requests", func(w http.ResponseWriter, _ *http.Request) { http.Error(w, "slow down", http.StatusTooManyRequests) },
			"failure=status http_status=429"},
		{"a refusal", func(w http.ResponseWriter, _ *http.Request) { http.Error(w, "no", http.StatusForbidden) },
			"failure=status http_status=403"},
		{"a redirect", func(w http.ResponseWriter, r *http.Request) { http.Redirect(w, r, "/elsewhere", http.StatusFound) },
			"failure=status http_status=302"},
		{"no answer in time", func(_ http.ResponseWriter, r *http.Request) { <-r.Context().Done() },
			"failure=request timed_out=true"},
		{"a body too large", answer(slices.Repeat([]byte(" "), 1<<20+1)), "failure=too-large"},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			h := withForms(t)
			h.client.Timeout = 200 * time.Millisecond
			h.open(t, "greenhouse", 1)
			if _, err := h.conn.Exec(context.Background(), `
				INSERT INTO posting_forms SELECT id, now() - interval '2 days', '2026-01-01', 2, 1 FROM postings`); err != nil {
				t.Fatal(err)
			}
			h.feeds["ottermere/jobs/1"] = c.answer
			source := h.greenhouse()
			source.Forms = h.client

			if ok := h.runner.Boards(context.Background(), source); !ok {
				t.Errorf("Boards reported a failure; log:\n%s", h.log)
			}

			h.expectForms(t, "1 read 2 1")
			if kept := h.strings(t, "SELECT (read_for = '2026-01-01' AND asked_at > now() - interval '1 minute')::text FROM posting_forms"); !slices.Equal(kept, []string{"true"}) {
				t.Error("the form is not recorded as asked for now and still read only for the earlier change")
			}
			h.expectLog(t, `level=WARN msg="forms read" source=greenhouse read=0 unknown=0 failed=1 left=0 `+c.detail)
			for _, private := range []string{"127.0.0.1", "jobs/", "ottermere", "Otter", "oops", "elsewhere"} {
				if strings.Contains(h.log.String(), private) {
					t.Errorf("the log holds %q:\n%s", private, h.log)
				}
			}
		})
	}
}

func TestASourceThatRefusesAFormIsAskedForNoMore(t *testing.T) {
	for _, code := range []int{http.StatusTooManyRequests, http.StatusForbidden} {
		t.Run(fmt.Sprint(code), func(t *testing.T) {
			h := withForms(t)
			h.open(t, "greenhouse", 4)
			h.open(t, "lever", 1)
			forms := &reader{answer: func(_ context.Context, id string) (*form.Counts, error) {
				if id == "2" {
					return nil, status(code)
				}
				return &form.Counts{}, nil
			}}
			other := &reader{answer: shortForm}

			if ok := h.runner.Boards(context.Background(),
				Source{Name: "greenhouse", Forms: forms}, Source{Name: "lever", Forms: other}); !ok {
				t.Errorf("Boards reported a failure; log:\n%s", h.log)
			}

			if !slices.Equal(forms.asked, []string{"1", "2"}) || !slices.Equal(other.asked, []string{"1"}) {
				t.Errorf("asked for %q and, of the other source, %q; want 1 and 2, and 1", forms.asked, other.asked)
			}
			h.expectForms(t, "1 read 0 0", "2 asked - -", "1 read 1 0")
			h.expectLog(t, fmt.Sprintf(`level=WARN msg="forms read" source=greenhouse read=1 unknown=0 failed=1 left=2 failure=status http_status=%d`, code))
			h.expectLog(t, `level=INFO msg="forms read" source=lever read=1 unknown=0 failed=0 left=0`)
		})
	}
}

func TestThreeFailuresInARowEndASourcesForms(t *testing.T) {
	cases := []struct {
		name   string
		failed []string // the rest are answered, as 404
		asked  int
		left   int
	}{
		{"three in a row", []string{"2", "3", "4", "5"}, 4, 3},
		{"never three in a row", []string{"1", "2", "4", "5", "7"}, 7, 0},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			h := withForms(t)
			h.open(t, "greenhouse", 7)
			forms := &reader{answer: func(_ context.Context, id string) (*form.Counts, error) {
				if slices.Contains(c.failed, id) {
					return nil, feed.ErrRequest
				}
				return nil, status(http.StatusNotFound)
			}}

			if ok := h.runner.Boards(context.Background(), Source{Name: "greenhouse", Forms: forms}); !ok {
				t.Errorf("Boards reported a failure; log:\n%s", h.log)
			}

			if len(forms.asked) != c.asked || len(h.forms(t)) != c.asked {
				t.Errorf("asked for %q and stored %q, want the first %d", forms.asked, h.forms(t), c.asked)
			}
			if !strings.Contains(h.log.String(), fmt.Sprintf("left=%d ", c.left)) {
				t.Errorf("log does not say %d are left:\n%s", c.left, h.log)
			}
		})
	}
}

func TestFormsThatFailEveryDayDoNotKeepAnotherFromBeingRead(t *testing.T) {
	h := withForms(t)
	h.open(t, "greenhouse", 4)
	exec := func(statement string) {
		t.Helper()
		if _, err := h.conn.Exec(context.Background(), statement); err != nil {
			t.Fatal(err)
		}
	}
	// The oldest was read as a short form, and its job has changed since.
	exec(`INSERT INTO posting_forms (posting_id, asked_at, read_for, written_answers, long_answers)
		SELECT id, now() - interval '2 days', '2026-10-01', 0, 0 FROM postings WHERE external_id = '4'`)
	forms := &reader{answer: func(_ context.Context, id string) (*form.Counts, error) {
		if id != "4" {
			return nil, feed.ErrTooLarge
		}
		return &form.Counts{Written: 5, Long: 5}, nil
	}}

	for range 2 {
		h.runner.Boards(context.Background(), Source{Name: "greenhouse", Forms: forms})
		exec("UPDATE posting_forms SET asked_at = asked_at - interval '1 day'")
	}

	h.expectForms(t, "1 asked - -", "2 asked - -", "3 asked - -", "4 read 5 5")
}

func TestARunAsksForThreeHundredFormsAndLeavesTheRest(t *testing.T) {
	h := withForms(t)
	h.open(t, "greenhouse", 302)
	forms := &reader{answer: shortForm}

	if ok := h.runner.Boards(context.Background(), Source{Name: "greenhouse", Forms: forms}); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}

	if len(forms.asked) != 300 {
		t.Errorf("asked for %d forms, want 300", len(forms.asked))
	}
	h.expectLog(t, `level=INFO msg="forms read" source=greenhouse read=300 unknown=0 failed=0 left=2`)
}

func TestTwoFormsAreAskedForAtLeastHalfASecondApartWhateverTheirSource(t *testing.T) {
	h := newHarness(t) // which leaves the runner as the commands make it
	h.open(t, "greenhouse", 1)
	h.open(t, "lever", 1)
	forms := &reader{answer: shortForm}

	h.runner.Boards(context.Background(), Source{Name: "greenhouse", Forms: forms}, Source{Name: "lever", Forms: forms})

	if len(forms.at) != 2 {
		t.Fatalf("asked for %d forms, want 2", len(forms.at))
	}
	if gap := forms.at[1].Sub(forms.at[0]); gap < 500*time.Millisecond {
		t.Errorf("asked for the second form %v after the first", gap)
	}
}

// endInThePause ends a run once it waits between two forms. Only the run's own
// goroutine shows that it does: a form can be seen in the database before the run
// has counted it, and a run ended then does not count it.
func endInThePause(t *testing.T, ctx context.Context, end context.CancelFunc) {
	defer end()
	stacks := make([]byte, 1<<20)
	for giveUp := time.Now().Add(time.Minute); ctx.Err() == nil; time.Sleep(time.Millisecond) {
		if bytes.Contains(stacks[:runtime.Stack(stacks, true)], []byte("run.waitUntil(")) {
			return
		}
		if time.Now().After(giveUp) {
			t.Error("the run never came to waitUntil, where it waits between two forms")
			return
		}
	}
}

func TestFormsStopWhenTheRunsTimeEnds(t *testing.T) {
	for name, pause := range map[string]time.Duration{
		"while a form is awaited": time.Millisecond, "in the pause between two": time.Hour,
	} {
		t.Run(name, func(t *testing.T) {
			h := withForms(t)
			h.runner.betweenForms = pause
			h.open(t, "greenhouse", 3)
			ctx, end := context.WithCancel(context.Background())
			defer end()
			forms := &reader{answer: func(_ context.Context, id string) (*form.Counts, error) {
				if pause == time.Hour {
					go endInThePause(t, ctx, end)
				} else if id == "2" {
					end()
					return nil, feed.ErrRequest
				}
				return &form.Counts{}, nil
			}}

			if ok := h.runner.Boards(ctx, Source{Name: "greenhouse", Forms: forms}); !ok {
				t.Errorf("Boards reported a failure; log:\n%s", h.log)
			}

			h.expectForms(t, "1 read 0 0")
			h.expectLog(t, `level=WARN msg="forms read" source=greenhouse read=1 unknown=0 failed=0 left=2 reason=interrupted`)
			h.expectFormsUnlocked(t)
		})
	}
}

func TestASourceWithNoFormLeftIsNotSaidToBeInterrupted(t *testing.T) {
	h := withForms(t)
	h.open(t, "lever", 1)
	h.open(t, "greenhouse", 1) // the newer, so the first due
	ctx, end := context.WithCancel(context.Background())
	defer end()
	greenhouse := &reader{answer: shortForm}
	lever := &reader{answer: func(context.Context, string) (*form.Counts, error) {
		end()
		return nil, feed.ErrRequest
	}}

	h.runner.Boards(ctx, Source{Name: "greenhouse", Forms: greenhouse}, Source{Name: "lever", Forms: lever})

	h.expectLog(t, `level=INFO msg="forms read" source=greenhouse read=1 unknown=0 failed=0 left=0`)
	h.expectLog(t, `level=WARN msg="forms read" source=lever read=0 unknown=0 failed=0 left=1 reason=interrupted`)
}

// expectFormsUnlocked fails the test unless another run could read forms now.
func (h *harness) expectFormsUnlocked(t *testing.T) {
	t.Helper()
	ctx := context.Background()
	other, err := store.Connect(ctx, testdb.URL())
	if err != nil {
		t.Fatal(err)
	}
	defer other.Close(ctx)
	if _, err := other.LockForms(ctx); err != nil {
		t.Errorf("the lock on forms was not released: %v", err)
	}
}

func TestARunThatEndedAtItsBoardsSaysItReadNoForm(t *testing.T) {
	h := withForms(t)
	h.open(t, "greenhouse", 1)
	ctx, end := context.WithCancel(context.Background())
	end()
	forms := &reader{answer: shortForm}

	if ok := h.runner.forms(ctx, []Source{{Name: "greenhouse", Forms: forms}}); !ok || len(forms.asked) != 0 {
		t.Errorf("forms reported %t after asking for %q, want true and none", ok, forms.asked)
	}
	h.expectLog(t, `level=WARN msg="forms not read" outcome=skipped reason=interrupted`)
}

func TestFormsAnotherRunIsReadingAreLeftToIt(t *testing.T) {
	ctx := context.Background()
	h := withForms(t)
	h.open(t, "greenhouse", 1)
	other, err := store.Connect(ctx, testdb.URL())
	if err != nil {
		t.Fatal(err)
	}
	defer other.Close(ctx)
	if _, err := other.LockForms(ctx); err != nil {
		t.Fatal(err)
	}
	forms := &reader{answer: shortForm}

	if ok := h.runner.Boards(ctx, Source{Name: "greenhouse", Forms: forms}); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}

	if len(forms.asked) != 0 {
		t.Errorf("asked for %q, want none", forms.asked)
	}
	h.expectLog(t, `level=INFO msg="forms not read" outcome=skipped reason=locked`)
}

func TestADatabaseThatFailsWhileFormsAreReadFailsTheRun(t *testing.T) {
	h := withForms(t)
	h.open(t, "greenhouse", 3)
	forms := &reader{answer: func(ctx context.Context, id string) (*form.Counts, error) {
		if id == "2" { // as a database restart would, end the run's session
			if _, err := h.conn.Exec(ctx, `
				SELECT pg_terminate_backend(pid, 5000) FROM pg_stat_activity
				WHERE datname = current_database() AND pid <> pg_backend_pid()`); err != nil {
				return nil, err
			}
		}
		return &form.Counts{}, nil
	}}

	if ok := h.runner.Boards(context.Background(), Source{Name: "greenhouse", Forms: forms}); ok {
		t.Error("Boards reported success")
	}

	if !slices.Equal(forms.asked, []string{"1", "2"}) {
		t.Errorf("asked for %q, want none after the database failed", forms.asked)
	}
	h.expectForms(t, "1 read 0 0")
	if log := h.log.String(); !strings.Contains(log, `level=ERROR msg="forms not stored" failure=database`) ||
		!strings.Contains(log, "read=1 unknown=0 failed=0 left=2") {
		t.Errorf("log does not say the forms were not stored, and how many are left:\n%s", log)
	}
}

// A source's reader is all that has its forms asked for. Without one none is
// asked for, and what is stored stays.
func TestARunWhoseSourcesHaveNoReaderOfFormsAsksForNone(t *testing.T) {
	h := withForms(t)
	asked := false
	h.feeds["ottermere"] = answer(fixture)
	for _, id := range []string{"1001", "1002", "1003"} {
		h.feeds["ottermere/jobs/"+id] = func(http.ResponseWriter, *http.Request) { asked = true }
	}
	h.runner.Boards(context.Background(), h.greenhouse("ottermere"))
	if _, err := h.conn.Exec(context.Background(), `
		INSERT INTO posting_forms SELECT id, now() - interval '9 days', NULL, 1, 0 FROM postings WHERE external_id = '1001'`); err != nil {
		t.Fatal(err)
	}
	before := h.strings(t, "SELECT posting_forms::text FROM posting_forms")
	h.log.Reset()

	if ok := h.runner.Boards(context.Background(), h.greenhouse("ottermere")); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}

	if after := h.strings(t, "SELECT posting_forms::text FROM posting_forms"); asked || !reflect.DeepEqual(after, before) {
		t.Errorf("asked for a form: %t; stored %q, want %q still", asked, after, before)
	}
	if strings.Contains(h.log.String(), "form") {
		t.Errorf("the log speaks of forms:\n%s", h.log)
	}
}
