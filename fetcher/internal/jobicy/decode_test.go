package jobicy

import (
	"encoding/json"
	"errors"
	"os"
	"reflect"
	"strings"
	"testing"
	"time"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/posting"
)

func readFixture(t *testing.T, name string) []byte {
	t.Helper()
	body, err := os.ReadFile("testdata/" + name)
	if err != nil {
		t.Fatal(err)
	}
	return body
}

// pageWith is a last page of one job, built from a valid page and job that
// change edits.
func pageWith(t *testing.T, change func(page, job map[string]any)) []byte {
	t.Helper()
	job := map[string]any{
		"id":             77,
		"url":            "https://jobicy.com/jobs/77-tide-editor",
		"jobTitle":       "Tide Editor",
		"companyName":    "Quillfeather",
		"jobGeo":         "USA",
		"jobLevel":       "Senior",
		"jobDescription": "<p>Hello</p>",
		"pubDate":        "2026-12-01T08:30:00+00:00",
		"expiryDate":     "2099-01-17T23:59:59+00:00",
	}
	page := map[string]any{"success": true, "jobs": []any{job}, "hasMore": false, "nextCursor": nil}
	change(page, job)
	body, err := json.Marshal(page)
	if err != nil {
		t.Fatal(err)
	}
	return body
}

// decodeOne is the only job on the page pageWith builds.
func decodeOne(t *testing.T, change func(job map[string]any)) posting.Posting {
	t.Helper()
	postings, _, err := decodePage(pageWith(t, func(_, job map[string]any) { change(job) }))
	if err != nil || len(postings) != 1 {
		t.Fatalf("decodePage gave %d postings and error %v, want one posting", len(postings), err)
	}
	return postings[0]
}

func TestDecodeReadsAPageIntoTypedPostingsAndWhereTheNextIs(t *testing.T) {
	postings, next, err := decodePage(readFixture(t, "first-page.json"))
	if err != nil {
		t.Fatalf("decodePage: %v", err)
	}
	at := func(value string) *time.Time {
		moment, err := time.Parse(time.RFC3339, value)
		if err != nil {
			t.Fatal(err)
		}
		return &moment
	}
	want := []posting.Posting{
		{
			ExternalID:       "5001",
			Title:            "Ferry Data Engineer",
			CompanyName:      "Ottermere Analytics",
			Location:         "France; Germany",
			URL:              "https://jobicy.com/jobs/5001-ferry-data-engineer",
			ContentHTML:      "<p>Keep the ferries &amp; their timetables running.</p>",
			FirstPublishedAt: at("2026-12-01T08:30:00+00:00"),
			PaySummary:       "EUR 62000 to 74500 per year",
			Workplace:        posting.Remote,
			SourceLevel:      "Senior",
			ExpiresAt:        at("2099-01-17T23:59:59+00:00"),
		},
		{
			ExternalID:       "5002",
			Title:            "Quay Host",
			CompanyName:      "Larkspur Ferries",
			Location:         "USA",
			URL:              "https://jobicy.com/jobs/5002-quay-host",
			ContentHTML:      "<p>Greet passengers from afar.</p>",
			FirstPublishedAt: at("2026-11-30T16:00:00+00:00"),
			PaySummary:       "from USD 22 per hour",
			Workplace:        posting.Remote,
			ExpiresAt:        at("2099-01-17T23:59:59+00:00"),
		},
	}
	if !reflect.DeepEqual(postings, want) {
		t.Errorf("decoded\n%+v\nwant\n%+v", postings, want)
	}
	if next != "b2xkZXI=/+" {
		t.Errorf("the next page is at %q", next)
	}
	if _, next, err := decodePage(readFixture(t, "second-page.json")); next != "" || err != nil {
		t.Errorf("after the last page comes %q, error %v, want neither", next, err)
	}
}

func TestDecodeReadsWhatAJobMayLeaveOutOrWriteAnotherWay(t *testing.T) {
	bare := decodeOne(t, func(job map[string]any) {
		for _, field := range []string{"companyName", "jobGeo", "jobLevel", "jobDescription", "expiryDate"} {
			delete(job, field)
		}
	})
	if bare.CompanyName+bare.Location+bare.SourceLevel+bare.ContentHTML+bare.PaySummary != "" || bare.ExpiresAt != nil {
		t.Errorf("decoded %+v, want every field Jobicy left out empty", bare)
	}
	said := decodeOne(t, func(job map[string]any) {
		job["jobTitle"] = "Tide\x00 Editor "
		job["jobGeo"] = "Canada,  USA"
		job["jobLevel"] = "Midweight,  Senior"
		job["salaryMin"], job["salaryMax"], job["salaryCurrency"], job["salaryPeriod"] = 3000, "4,000", "EUR", "monthly"
	})
	if said.Title != "Tide Editor" || said.Location != "Canada; USA" || said.SourceLevel != "Midweight, Senior" ||
		said.PaySummary != "from EUR 3000 per month" {
		t.Errorf("decoded %+v", said)
	}
}

func TestDecodeKeepsEachShortTextShortAndOnOneLine(t *testing.T) {
	long := "Tide\nEditor\u202e " + strings.Repeat("é", 1000)
	want := "Tide Editor " + strings.Repeat("é", 488)
	got := decodeOne(t, func(job map[string]any) {
		job["jobTitle"], job["companyName"], job["jobGeo"], job["jobLevel"] = long, long, long+", USA", long
		job["salaryMin"], job["salaryPeriod"] = 3000, "per\u202e\ntide"
	})
	if got.Title != want || got.CompanyName != want || got.Location != want+"; USA" || got.SourceLevel != want ||
		got.PaySummary != "from 3000 per tide" {
		t.Errorf("decoded %+v, want 500 characters of each on one line", got)
	}
}

func TestDecodePutsThePayPeriodInWords(t *testing.T) {
	for period, want := range map[string]string{
		"yearly": "USD 20 to 30 per year", "monthly": "USD 20 to 30 per month", "hourly": "USD 20 to 30 per hour",
		"per voyage": "USD 20 to 30 per voyage", "": "USD 20 to 30",
	} {
		got := decodeOne(t, func(job map[string]any) {
			job["salaryMin"], job["salaryMax"], job["salaryCurrency"], job["salaryPeriod"] = 20, 30, "USD", period
		})
		if got.PaySummary != want {
			t.Errorf("pay by %q is %q, want %q", period, got.PaySummary, want)
		}
	}
}

func TestDecodeRefusesWhatIsNotAPageOfTheFeed(t *testing.T) {
	with := func(field string, value any) []byte {
		return pageWith(t, func(page, _ map[string]any) { page[field] = value })
	}
	cases := map[string][]byte{
		"malformed JSON":             []byte(`{"success": true, "jobs": [`),
		"null":                       []byte(`null`),
		"an error":                   []byte(`{"success": false, "error": "Unsupported location"}`),
		"no success":                 with("success", false),
		"no list of jobs":            with("jobs", nil),
		"no word on a next page":     with("hasMore", nil),
		"a next page with no cursor": with("hasMore", true),
		"an id that is text":         pageWith(t, func(_, job map[string]any) { job["id"] = "77" }),
	}
	for name, body := range cases {
		t.Run(name, func(t *testing.T) {
			if _, _, err := decodePage(body); !errors.Is(err, feed.ErrDecode) {
				t.Errorf("decodePage error = %v, want ErrDecode", err)
			}
		})
	}
}

func TestDecodeRefusesAnInvalidJobNamingTheCheckItFailed(t *testing.T) {
	cases := []struct {
		name, check string
		value       any
	}{
		{"no id", "id", nil},
		{"an id of zero", "id", 0},
		{"an id the status request would refuse", "id", 9007199254740992},
		{"no title", "jobTitle", nil},
		{"a blank title", "jobTitle", " \x00 "},
		{"no address", "url", nil},
		{"an address on another site", "url", "https://jobs.example.com/77"},
		{"a site whose name begins like Jobicy's", "url", "https://jobicy.com.example.com/jobs/77"},
		{"an address over plain HTTP", "url", "http://jobicy.com/jobs/77"},
		{"no time of publishing", "pubDate", nil},
		{"a time of publishing in words", "pubDate", "yesterday"},
		{"an expiry in words", "expiryDate", "soon"},
		{"a time of publishing past the last year there is", "pubDate", "9999-12-31T23:59:59-05:00"},
		{"a time of publishing before the first year there is", "pubDate", "0001-01-01T00:00:00+01:00"},
		{"an expiry past the last year there is", "expiryDate", "9999-12-31T23:59:59-05:00"},
		{"an expiry before the first year there is", "expiryDate", "0001-01-01T00:00:00+01:00"},
		{"an address too long to keep", "url", "https://jobicy.com/jobs/" + strings.Repeat("7", 2048)},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, _, err := decodePage(pageWith(t, func(_, job map[string]any) { job[c.check] = c.value }))
			var invalid *feed.InvalidPostingError
			if !errors.As(err, &invalid) {
				t.Fatalf("decodePage error = %v, want an InvalidPostingError", err)
			}
			wantID := "77"
			if c.check == "id" {
				wantID = ""
			}
			if want := (feed.InvalidPostingError{Position: 1, ID: wantID, Check: c.check}); *invalid != want {
				t.Errorf("refused as %+v, want %+v", *invalid, want)
			}
		})
	}
}

func TestDecodeStatusesReadsTheThreeWordsAndRefusesAnyOther(t *testing.T) {
	answers, err := decodeStatuses([]byte(`{"success": true, "jobs": [{"id": 1, "status": "active"},
		{"id": 9007199254740991, "status": "closed"}, {"id": 3, "status": "unknown"}]}`))
	want := map[string]posting.Status{"1": posting.Open, "9007199254740991": posting.Closed, "3": posting.Unknown}
	if err != nil || !reflect.DeepEqual(answers, want) {
		t.Errorf("read %v and error %v, want %v", answers, err, want)
	}
	for name, body := range map[string]string{
		"malformed JSON":  `{"success": true, "jobs": [`,
		"an error":        `{"success": false, "error": "Too many ids"}`,
		"an unknown word": `{"success": true, "jobs": [{"id": 1, "status": "paused"}]}`,
	} {
		_, err := decodeStatuses([]byte(body))
		if !errors.Is(err, feed.ErrDecode) {
			t.Errorf("%s: error = %v, want ErrDecode", name, err)
		}
		if err != nil && strings.Contains(err.Error(), "paused") {
			t.Errorf("the error %q quotes the answer", err)
		}
	}
}
