package run

import (
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"reflect"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/philbenson/job-board/fetcher/internal/jobicy"
	"github.com/philbenson/job-board/fetcher/internal/store"
)

// site is a stand-in for Jobicy, whose feed lists only its newest jobs.
type site struct {
	pages    [][]int        // the ids of the jobs on each page of the feed
	statuses map[int]string // what it answers about a job asked for by id
	refuse   string         // a request whose path and query hold this is answered with code
	code     int
	asked    []string // every request, in order
}

func (s *site) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	s.asked = append(s.asked, r.URL.Path+"?"+r.URL.RawQuery)
	if s.refuse != "" && strings.Contains(s.asked[len(s.asked)-1], s.refuse) {
		w.WriteHeader(s.code)
		return
	}
	answer := map[string]any{"success": true}
	jobs := []map[string]any{}
	if r.URL.Path == "/api/jobs/status" {
		for text := range strings.SplitSeq(r.URL.Query().Get("ids"), ",") {
			id, _ := strconv.Atoi(text)
			jobs = append(jobs, map[string]any{"id": id, "status": s.statuses[id]})
		}
	} else {
		at, _ := strconv.Atoi(r.URL.Query().Get("cursor")) // the first page has none
		for _, id := range s.pages[at] {
			jobs = append(jobs, map[string]any{
				"id": id, "jobTitle": "Tide Editor", "url": "https://jobicy.com/jobs/" + strconv.Itoa(id),
				"pubDate": "2026-12-01T08:30:00+00:00", "expiryDate": "2099-01-17T23:59:59+00:00",
			})
		}
		answer["hasMore"] = at+1 < len(s.pages)
		answer["nextCursor"] = strconv.Itoa(at + 1)
	}
	answer["jobs"] = jobs
	_ = json.NewEncoder(w).Encode(answer)
}

// jobicy is Jobicy as a source of a run, read from the stand-in.
func (h *harness) jobicy(t *testing.T, s *site) Source {
	t.Helper()
	server := httptest.NewServer(s)
	t.Cleanup(server.Close)
	client := jobicy.Client{BaseURL: server.URL, Places: []string{"usa"}}
	return Source{
		Name: jobicy.Source, Feed: client, Status: client, Lists: store.RecentOnly,
		Every: jobicy.BetweenPasses, Boards: []string{jobicy.Board},
	}
}

// daysPass moves everything stored this many days into the past.
func (h *harness) daysPass(t *testing.T, days int) {
	t.Helper()
	for _, statement := range []string{
		"UPDATE fetch_runs SET started_at = started_at - make_interval(days => $1), finished_at = finished_at - make_interval(days => $1)",
		"UPDATE postings SET first_seen_at = first_seen_at - make_interval(days => $1), last_seen_at = last_seen_at - make_interval(days => $1)",
	} {
		if _, err := h.conn.Exec(context.Background(), statement, days); err != nil {
			t.Fatal(err)
		}
	}
}

// openJobs is the open postings as "id days", the days since each was last seen.
func (h *harness) openJobs(t *testing.T) []string {
	t.Helper()
	return h.strings(t, `
		SELECT format('%s %s', external_id, extract(day FROM now() - last_seen_at))
		FROM postings WHERE closed_at IS NULL ORDER BY external_id`)
}

func TestAJobGoneFromARecentFeedStaysOpenAndFreshUntilItsSourceSaysItClosed(t *testing.T) {
	h := newHarness(t)
	s := &site{pages: [][]int{{1, 2}, {3, 4}}}
	source := h.jobicy(t, s)
	if ok := h.runner.Boards(context.Background(), source); !ok {
		t.Fatalf("the first run failed; log:\n%s", h.log)
	}
	h.daysPass(t, 2)
	s.pages, s.statuses, s.asked = [][]int{{4, 5}}, map[int]string{1: "active", 2: "closed", 3: "unknown"}, nil

	if ok := h.runner.Boards(context.Background(), source); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}

	if got, want := h.openJobs(t), []string{"1 0", "3 2", "4 0", "5 0"}; !reflect.DeepEqual(got, want) {
		t.Errorf("open jobs and days since each was seen: %q, want %q", got, want)
	}
	if want := "/api/jobs/status?ids=1%2C2%2C3"; len(s.asked) != 2 || s.asked[1] != want {
		t.Errorf("asked %q, want the feed and then %q", s.asked, want)
	}
	if got, want := h.runs(t), []string{"jobicy succeeded - 4/4/0", "jobicy succeeded - 3/1/1"}; !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q", got, want)
	}
}

func TestTheFirstPassAfterAnOutageClosesNothingOnOneUnknownAnswer(t *testing.T) {
	h := newHarness(t)
	s := &site{pages: [][]int{{1, 2}}, statuses: map[int]string{1: "unknown"}}
	source := h.jobicy(t, s)
	h.runner.Boards(context.Background(), source)
	h.daysPass(t, 2)
	s.refuse, s.code = "/api/jobs", 503
	h.runner.Boards(context.Background(), source)
	h.daysPass(t, 2)
	s.refuse, s.pages = "", [][]int{{2}}

	h.runner.Boards(context.Background(), source)

	if got, want := h.openJobs(t), []string{"1 4", "2 0"}; !reflect.DeepEqual(got, want) {
		t.Fatalf("after the first pass that finished, open jobs and days since each was seen: %q, want %q", got, want)
	}
	h.daysPass(t, 1)
	h.runner.Boards(context.Background(), source)
	if got, want := h.openJobs(t), []string{"2 0"}; !reflect.DeepEqual(got, want) {
		t.Errorf("after the second, open jobs %q, want %q", got, want)
	}
	want := []string{"jobicy succeeded - 2/2/0", "jobicy failed status 0/0/0", "jobicy succeeded - 1/0/0", "jobicy succeeded - 1/0/1"}
	if got := h.runs(t); !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q", got, want)
	}
}

func TestAPassOfARecentFeedThatFailsPartWayStoresNothing(t *testing.T) {
	cases := []struct {
		name            string
		adjust          func(*site, *Source)
		failure, detail string
	}{
		{"its second page", func(s *site, _ *Source) { s.refuse, s.code = "cursor=1", 500 }, "status", " http_status=500"},
		{"its status answer", func(s *site, _ *Source) { s.refuse, s.code = "/status", 503 }, "status", " http_status=503"},
		{"more pages than the cap", func(_ *site, source *Source) {
			client := source.Feed.(jobicy.Client)
			client.MaxPages = 1
			source.Feed = client
		}, "too-many-pages", ""},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			h := newHarness(t)
			s := &site{pages: [][]int{{1, 2}}}
			source := h.jobicy(t, s)
			h.runner.Boards(context.Background(), source)
			h.daysPass(t, 2)
			before := h.postings(t, jobicy.Board)
			s.pages, s.statuses = [][]int{{2, 3}, {4}}, map[int]string{1: "closed"}
			c.adjust(s, &source)

			if ok := h.runner.Boards(context.Background(), source); ok {
				t.Error("Boards reported success")
			}

			if after := h.postings(t, jobicy.Board); !reflect.DeepEqual(after, before) {
				t.Errorf("the failed pass changed the postings:\n got %q\nwant %q", after, before)
			}
			if got, want := h.runs(t), []string{"jobicy succeeded - 2/2/0", "jobicy failed " + c.failure + " 0/0/0"}; !reflect.DeepEqual(got, want) {
				t.Errorf("runs %q, want %q", got, want)
			}
			if report := "board=jobicy outcome=failed failure=" + c.failure + c.detail + "\n"; !strings.Contains(h.log.String(), report) {
				t.Errorf("log %q does not say %q", h.log, report)
			}
		})
	}
}

func TestAStartWithinTheHourAsksNothingRecordsNothingAndIsNoFailure(t *testing.T) {
	h := newHarness(t)
	s := &site{pages: [][]int{{1}}}
	source := h.jobicy(t, s)
	h.feeds["ottermere"] = answer(fixture)
	h.runner.Boards(context.Background(), source)
	asked := len(s.asked)
	h.log.Reset()

	if ok := h.runner.Boards(context.Background(), source, h.greenhouse("ottermere")); !ok {
		t.Errorf("a start held back by the hour failed the run; log:\n%s", h.log)
	}

	if len(s.asked) != asked {
		t.Errorf("the second start asked %q", s.asked[asked:])
	}
	if got, want := h.runs(t), []string{"jobicy succeeded - 1/1/0", "ottermere succeeded - 3/3/0"}; !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q", got, want)
	}
	want := `level=INFO msg="board not fetched" source=jobicy board=jobicy outcome=skipped reason=too-soon`
	if !strings.Contains(h.log.String(), want) {
		t.Errorf("log %q does not say %q", h.log, want)
	}
	if held := h.strings(t, "SELECT objid::text FROM pg_locks WHERE locktype = 'advisory' AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"); len(held) != 0 {
		t.Errorf("%d locks are still held, so no other run could read the board", len(held))
	}
}

func TestARefusalForAskingTooOftenIsOneFailureAndHoldsTheNextStartBack(t *testing.T) {
	h := newHarness(t)
	s := &site{pages: [][]int{{1}}, refuse: "/api/jobs", code: http.StatusTooManyRequests}
	source := h.jobicy(t, s)

	if ok := h.runner.Boards(context.Background(), source); ok {
		t.Error("Boards reported success")
	}
	if line := h.log.String(); !strings.Contains(line, "level=ERROR") || !strings.Contains(line, "failure=status http_status=429") {
		t.Errorf("log %q does not report the refusal", line)
	}
	s.refuse = ""
	h.runner.Boards(context.Background(), source)

	if len(s.asked) != 1 {
		t.Errorf("asked %q, want one request", s.asked)
	}
	if got, want := h.runs(t), []string{"jobicy failed status 0/0/0"}; !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q", got, want)
	}
}

// No source that a link can name limits how often it is read, but the count of
// the boards that links name holds for one that does.
func TestALinkedBoardHeldBackByTheHourIsCountedAsSkippedNotFailed(t *testing.T) {
	h := newHarness(t)
	h.feeds["larkspur"] = answer(fixture)
	h.paste(t, "larkspur", 9, false)
	hourly := h.greenhouse()
	hourly.Every = time.Hour
	h.runner.Boards(context.Background(), hourly)

	if ok := h.runner.Boards(context.Background(), hourly); !ok {
		t.Errorf("a start held back by the hour failed the run; log:\n%s", h.log)
	}
	lines := strings.Split(strings.TrimSpace(h.log.String()), "\n")
	if last := lines[len(lines)-1]; !strings.Contains(last, "read=0 failed=0 skipped=1") {
		t.Errorf("the last line counts the board another way: %s", last)
	}
}

func TestClosingABoardWhoseLastLinkWentLeavesJobicysJobsOpen(t *testing.T) {
	h := newHarness(t)
	source := h.jobicy(t, &site{pages: [][]int{{1}}})
	h.feeds["jobicy"] = answer(fixture) // a Greenhouse board of the same name, the nearest a link comes to Jobicy
	h.runner.Boards(context.Background(), source, h.greenhouse("jobicy"))
	h.paste(t, "jobicy", 5, true)
	source.Boards = nil // the settings no longer name any place

	if ok := h.runner.Boards(context.Background(), source, h.greenhouse()); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}
	if got, want := h.openJobs(t), []string{"1 0"}; !reflect.DeepEqual(got, want) {
		t.Errorf("open jobs %q, want Jobicy's alone, %q", got, want)
	}
}
