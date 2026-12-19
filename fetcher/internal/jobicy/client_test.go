package jobicy

import (
	"context"
	"errors"
	"fmt"
	"maps"
	"net/http"
	"net/http/httptest"
	"net/url"
	"reflect"
	"slices"
	"strconv"
	"strings"
	"testing"
	"time"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/posting"
)

// answer is what the stand-in for Jobicy sends to one request.
type answer struct {
	status int
	body   []byte
}

func ok(body []byte) answer { return answer{http.StatusOK, body} }

// shortestGap is the least time between two requests that keeps to Jobicy's
// limit, 30 a second. It is not the client's own pause, so a pause cut too
// short fails as one taken out does.
const shortestGap = time.Second / 30

// jobicy is a stand-in that gives these answers in turn, and the last of them
// again after that. It returns a client that asks it and what it was asked. A
// request that comes too soon after the one before fails the test.
func jobicy(t *testing.T, answers ...answer) (Client, *[]string) {
	t.Helper()
	var asked []string
	var last time.Time
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if gap := time.Since(last); gap < shortestGap {
			t.Errorf("request %d came %s after the one before, want %s or more", len(asked)+1, gap, shortestGap)
		}
		last = time.Now()
		given := answers[min(len(asked), len(answers)-1)]
		asked = append(asked, r.URL.Path+"?"+r.URL.RawQuery)
		w.WriteHeader(given.status)
		_, _ = w.Write(given.body)
	}))
	t.Cleanup(server.Close)
	return Client{BaseURL: server.URL, Places: []string{"usa", "canada"}}, &asked
}

func ids(postings []posting.Posting) []string {
	var found []string
	for _, p := range postings {
		found = append(found, p.ExternalID)
	}
	return found
}

func TestFetchReadsEveryPageWithOneFilterAndEachJobOnce(t *testing.T) {
	client, asked := jobicy(t, ok(readFixture(t, "first-page.json")), ok(readFixture(t, "second-page.json")))

	postings, err := client.Fetch(context.Background(), Board)

	// 5002 is on both pages, as it is when a job is posted while they are read.
	if want := []string{"5001", "5002", "5003"}; err != nil || !slices.Equal(ids(postings), want) {
		t.Errorf("Fetch gave %q and error %v, want %q", ids(postings), err, want)
	}
	first := url.Values{"count": {"100"}, "geo": {"usa,canada"}}
	second := url.Values{"count": {"100"}, "geo": {"usa,canada"}, "cursor": {"b2xkZXI=/+"}}
	if want := []string{"/api/jobs?" + first.Encode(), "/api/jobs?" + second.Encode()}; !slices.Equal(*asked, want) {
		t.Errorf("asked %q, want %q", *asked, want)
	}
}

func TestFetchGivesNothingWhenAnyPageFails(t *testing.T) {
	first := ok(readFixture(t, "first-page.json"))
	cases := []struct {
		name  string
		then  answer
		check func(err error) bool
	}{
		{"a page that is refused", answer{http.StatusInternalServerError, nil}, func(err error) bool {
			return errors.Is(err, feed.ErrStatus)
		}},
		{"a job that fails its check, third in the whole feed", ok(pageWith(t, func(_, job map[string]any) { job["id"] = 0 })),
			func(err error) bool {
				var invalid *feed.InvalidPostingError
				return errors.As(err, &invalid) && invalid.Position == 3
			}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			client, _ := jobicy(t, first, c.then)
			if postings, err := client.Fetch(context.Background(), Board); postings != nil || !c.check(err) {
				t.Errorf("Fetch gave %d postings and error %v", len(postings), err)
			}
		})
	}
}

func TestFetchStopsAtTheCapRatherThanReadWithoutEnd(t *testing.T) {
	client, asked := jobicy(t, ok(readFixture(t, "first-page.json"))) // which always says there is another
	client.MaxPages = 3

	postings, err := client.Fetch(context.Background(), Board)

	if postings != nil || !errors.Is(err, feed.ErrTooManyPages) || len(*asked) != 3 {
		t.Errorf("Fetch gave %d postings and error %v after %d requests, want ErrTooManyPages after 3",
			len(postings), err, len(*asked))
	}
}

func TestFetchLeavesOutAJobWhoseExpiryHasPassed(t *testing.T) {
	client, _ := jobicy(t, ok(pageWith(t, func(page, job map[string]any) {
		expired := maps.Clone(job)
		expired["id"], expired["expiryDate"] = 76, "2026-01-01T00:00:00+00:00"
		page["jobs"] = []any{expired, job}
	})))
	if postings, err := client.Fetch(context.Background(), Board); err != nil || !slices.Equal(ids(postings), []string{"77"}) {
		t.Errorf("Fetch gave %q and error %v, want the other job alone", ids(postings), err)
	}
}

func TestStatusesAsksAboutAHundredJobsAtATime(t *testing.T) {
	var asked, batches []string
	want := map[string]posting.Status{}
	for id := range 101 {
		asked = append(asked, strconv.Itoa(id+1))
		want[strconv.Itoa(id+1)] = posting.Closed
	}
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		batch := r.URL.Query().Get("ids")
		batches = append(batches, r.URL.Path+" "+batch)
		var jobs []string
		for id := range strings.SplitSeq(batch, ",") {
			jobs = append(jobs, fmt.Sprintf(`{"id": %s, "status": "closed"}`, id))
		}
		fmt.Fprintf(w, `{"success": true, "jobs": [%s]}`, strings.Join(jobs, ","))
	}))
	defer server.Close()

	answers, err := Client{BaseURL: server.URL}.Statuses(context.Background(), asked)

	if err != nil || !reflect.DeepEqual(answers, want) {
		t.Errorf("Statuses gave %d answers and error %v, want 101", len(answers), err)
	}
	if want := []string{"/api/jobs/status " + strings.Join(asked[:100], ","), "/api/jobs/status 101"}; !slices.Equal(batches, want) {
		t.Errorf("asked %q, want %q", batches, want)
	}
}

func TestStatusesWithNothingToAskAboutAsksNothing(t *testing.T) {
	client, asked := jobicy(t, answer{http.StatusInternalServerError, nil})
	answers, err := client.Statuses(context.Background(), nil)
	if answers == nil || err != nil || len(*asked) != 0 {
		t.Errorf("Statuses gave %v and error %v after %d requests, want no answers and no request", answers, err, len(*asked))
	}
}

func TestStatusesGivesNothingWhenAJobIsLeftUnanswered(t *testing.T) {
	client, _ := jobicy(t, ok([]byte(`{"success": true, "jobs": [{"id": 1, "status": "active"}]}`)))
	if answers, err := client.Statuses(context.Background(), []string{"1", "2"}); answers != nil || !errors.Is(err, feed.ErrDecode) {
		t.Errorf("Statuses gave %v and error %v, want ErrDecode", answers, err)
	}
}

func TestARefusalForAskingTooOftenIsNotAskedAgain(t *testing.T) {
	asks := map[string]func(Client) error{
		"a page":   func(c Client) error { _, err := c.Fetch(context.Background(), Board); return err },
		"a status": func(c Client) error { _, err := c.Statuses(context.Background(), []string{"1"}); return err },
	}
	for name, ask := range asks {
		client, asked := jobicy(t, answer{http.StatusTooManyRequests, nil})
		var refused *feed.StatusError
		if err := ask(client); !errors.As(err, &refused) || refused.Code != http.StatusTooManyRequests || len(*asked) != 1 {
			t.Errorf("%s: error %v after %d requests, want the 429 after one", name, err, len(*asked))
		}
	}
}
