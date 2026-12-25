package lever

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

const id = "3f1c5a52-0000-4000-8000-000000000009"

func readFixture(t *testing.T) []byte {
	t.Helper()
	body, err := os.ReadFile("testdata/board.json")
	if err != nil {
		t.Fatal(err)
	}
	return body
}

// feedWith is a one-posting feed built from a valid job that change edits.
func feedWith(t *testing.T, change func(job map[string]any)) []byte {
	t.Helper()
	job := map[string]any{
		"id":          id,
		"text":        "Platform Engineer",
		"hostedUrl":   "https://jobs.example.com/larkspur/" + id,
		"createdAt":   1789300800000,
		"categories":  map[string]any{"location": "Lisbon"},
		"description": "<p>Hello</p>",
	}
	change(job)
	body, err := json.Marshal([]any{job})
	if err != nil {
		t.Fatal(err)
	}
	return body
}

// decodeOne is the only posting in the feed feedWith builds.
func decodeOne(t *testing.T, change func(job map[string]any)) posting.Posting {
	t.Helper()
	postings, err := Decode(feedWith(t, change))
	if err != nil || len(postings) != 1 {
		t.Fatalf("Decode gave %d postings and error %v, want one posting", len(postings), err)
	}
	return postings[0]
}

func TestDecodeReadsTheFixtureIntoTypedPostings(t *testing.T) {
	postings, err := Decode(readFixture(t))
	if err != nil {
		t.Fatalf("Decode: %v", err)
	}
	first := time.Date(2026, 9, 13, 12, 0, 0, 0, time.UTC)
	second := time.Date(2026, 9, 27, 12, 0, 0, 0, time.UTC)
	want := []posting.Posting{
		{
			ExternalID: "3f1c5a52-0000-4000-8000-000000000001",
			Title:      "Platform Engineer",
			Location:   "Lisbon; Remote, Portugal",
			URL:        "https://jobs.example.com/larkspur/3f1c5a52-0000-4000-8000-000000000001",
			ContentHTML: "<div>Keep the ferries &amp; their timetables running.</div>" +
				"<h3>What you&#39;ll do</h3><ul><li>Plan routes</li><li>Watch the tides</li></ul>" +
				"<h3>Boats &amp; you</h3><ul><li>Two years afloat</li></ul>" +
				"<div>We reply to every application.</div>" +
				"<p>Plus a yearly ferry pass.</p>",
			FirstPublishedAt: &first,
			PaySummary:       "EUR 62000 to 74500.5 per year",
			Workplace:        posting.Hybrid,
		},
		{
			ExternalID:       "3f1c5a52-0000-4000-8000-000000000002",
			Title:            "Quay Host",
			Location:         "Porto",
			URL:              "https://jobs.example.com/larkspur/3f1c5a52-0000-4000-8000-000000000002",
			ContentHTML:      "<div>Greet passengers at the quay.</div>",
			FirstPublishedAt: &second,
			Workplace:        posting.OnSite,
		},
	}
	if !reflect.DeepEqual(postings, want) {
		t.Errorf("decoded:\n got %+v\nwant %+v", postings, want)
	}
}

func TestDecodeLeavesAbsentOptionalFieldsEmpty(t *testing.T) {
	got := decodeOne(t, func(job map[string]any) {
		delete(job, "createdAt")
		delete(job, "description")
		job["categories"] = map[string]any{"location": nil}
		job["salaryRange"] = nil
		job["lists"] = nil
	})
	want := posting.Posting{ExternalID: id, Title: "Platform Engineer", URL: "https://jobs.example.com/larkspur/" + id}
	if !reflect.DeepEqual(got, want) {
		t.Errorf("decoded %+v, want %+v", got, want)
	}
}

func TestDecodeStripsTheNULCharacterFromEveryTextField(t *testing.T) {
	got := decodeOne(t, func(job map[string]any) {
		job["text"] = "\x00Platform\x00 Engineer"
		job["hostedUrl"] = "https://jobs.example.com/lark\x00spur/9"
		job["categories"] = map[string]any{"location": "Lis\x00bon"}
		job["description"] = "<p>Hel\x00lo</p>"
		job["lists"] = []any{map[string]any{"text": "Yo\x00u", "content": "<li>Af\x00loat</li>"}}
		job["salaryRange"] = map[string]any{"min": 1, "currency": "E\x00UR", "interval": "per-\x00day"}
	})
	if got.Title != "Platform Engineer" || got.URL != "https://jobs.example.com/larkspur/9" || got.Location != "Lisbon" ||
		got.PaySummary != "from EUR 1 per day" {
		t.Errorf("decoded %+v, want every line without the NUL character", got)
	}
	if strings.ContainsAny(got.ContentHTML, "\x00\uFFFD") {
		t.Errorf("the description %q kept a trace of the NUL character", got.ContentHTML)
	}
}

func TestDecodeKeepsEachShortTextShortAndOnOneLine(t *testing.T) {
	long := "Platform\nEngineer\u202e " + strings.Repeat("é", 1000)
	want := "Platform Engineer " + strings.Repeat("é", 482)
	got := decodeOne(t, func(job map[string]any) {
		job["text"], job["categories"] = long, map[string]any{"location": long, "allLocations": []any{"Lisbon"}}
		job["salaryDescriptionPlain"] = "From\u202e EUR\n60"
	})
	if got.Title != want || got.Location != want+"; Lisbon" || got.PaySummary != "From EUR 60" {
		t.Errorf("decoded %+v, want 500 characters of each on one line", got)
	}
}

func TestDecodeWritesThePayFromWhatTheRangeHolds(t *testing.T) {
	cases := []struct {
		name  string
		given map[string]any
		want  string
	}{
		{"both bounds", map[string]any{"min": 30, "max": 45, "currency": "USD", "interval": "per-hour-wage"}, "USD 30 to 45 per hour"},
		{"one amount twice", map[string]any{"min": 90000, "max": 90000, "currency": "USD", "interval": "per-year-salary"}, "USD 90000 per year"},
		{"only a lowest", map[string]any{"min": 90000, "currency": "USD", "interval": "per-year-salary"}, "from USD 90000 per year"},
		{"only a highest", map[string]any{"max": 90000, "currency": "USD", "interval": "one-time"}, "up to USD 90000 one time"},
		{"no interval", map[string]any{"min": 90000, "max": 90000, "currency": "USD"}, "USD 90000"},
		{"no amount", map[string]any{"currency": "USD", "interval": "per-year-salary"}, ""},
		{"no bound but zeros", map[string]any{"min": 0, "max": 0, "currency": "USD", "interval": "per-year-salary"}, ""},
		{"a zero, then an amount", map[string]any{"min": 0, "max": 90000, "currency": "USD"}, "up to USD 90000"},
		{"an amount below zero", map[string]any{"min": -1, "max": 90000, "currency": "USD"}, "up to USD 90000"},
		{"an empty string", map[string]any{"min": "", "max": 90000, "currency": "USD"}, "up to USD 90000"},
		{"words", map[string]any{"min": "90,000", "max": "competitive", "currency": "USD"}, ""},
		{"a number in quotes", map[string]any{"min": "90000", "currency": "USD"}, ""},
		{"an amount of another shape", map[string]any{"min": []any{1}, "max": map[string]any{}, "currency": "USD"}, ""},
		{"a number no table could hold", map[string]any{"min": json.Number("1e999"), "currency": "USD"}, ""},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			got := decodeOne(t, func(job map[string]any) { job["salaryRange"] = c.given })
			if got.PaySummary != c.want {
				t.Errorf("pay %q, want %q", got.PaySummary, c.want)
			}
		})
	}
}

func TestDecodeTakesTheWordsOnPayWhenTheRangeSaysNothing(t *testing.T) {
	long := strings.Repeat("é", 2*maxPayWords)
	cases := []struct {
		name         string
		words, given any
		want         string
	}{
		{"no range", "Between $50 and $60\n an hour, \x00plus tips ", nil, "Between $50 and $60 an hour, plus tips"},
		{"a range of zeros", "$50 an hour", map[string]any{"min": 0, "max": 0, "currency": "USD"}, "$50 an hour"},
		{"a range", "plus tips", map[string]any{"min": 50, "currency": "USD", "interval": "per-hour-wage"}, "from USD 50 per hour"},
		{"neither", nil, nil, ""},
		{"long words", long, nil, strings.Repeat("é", maxPayWords)},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			got := decodeOne(t, func(job map[string]any) {
				job["salaryRange"] = c.given
				job["salaryDescriptionPlain"] = c.words
			})
			if got.PaySummary != c.want {
				t.Errorf("pay %q, want %q", got.PaySummary, c.want)
			}
		})
	}
}

func TestDecodeReadsTheWorkplace(t *testing.T) {
	for said, want := range map[string]posting.Workplace{
		"remote": posting.Remote, "hybrid": posting.Hybrid, "onsite": posting.OnSite, "on-site": posting.OnSite,
		"unspecified": posting.NotSaid, "on a ferry": posting.NotSaid,
	} {
		if got := decodeOne(t, func(job map[string]any) { job["workplaceType"] = said }); got.Workplace != want {
			t.Errorf("workplaceType %q is %q, want %q", said, got.Workplace, want)
		}
	}
}

func TestDecodeAcceptsABoardWithNoPostings(t *testing.T) {
	if postings, err := Decode([]byte(`[]`)); err != nil || len(postings) != 0 {
		t.Errorf("Decode gave %d postings and error %v, want none", len(postings), err)
	}
}

func TestDecodeRefusesWhatIsNotTheFeed(t *testing.T) {
	cases := map[string][]byte{
		"malformed JSON":         []byte(`[{`),
		"null":                   []byte(`null`),
		"an object":              []byte(`{"ok": false, "error": "Document not found"}`),
		"trailing data":          []byte(`[] []`),
		"an id that is not text": feedWith(t, func(job map[string]any) { job["id"] = 2001 }),
	}
	for name, body := range cases {
		t.Run(name, func(t *testing.T) {
			if _, err := Decode(body); !errors.Is(err, feed.ErrDecode) {
				t.Errorf("Decode error = %v, want ErrDecode", err)
			}
		})
	}
}

func TestDecodeRefusesAnInvalidPostingNamingTheCheckItFailed(t *testing.T) {
	cases := []struct {
		name, check string
		change      func(job map[string]any)
	}{
		{"no id", "id", func(job map[string]any) { delete(job, "id") }},
		{"an id that could not be logged", "id", func(job map[string]any) { job["id"] = "9 board=other" }},
		{"no title", "text", func(job map[string]any) { delete(job, "text") }},
		{"a blank title", "text", func(job map[string]any) { job["text"] = " \x00 " }},
		{"no URL", "hostedUrl", func(job map[string]any) { delete(job, "hostedUrl") }},
		{"a script URL", "hostedUrl", func(job map[string]any) { job["hostedUrl"] = "javascript:alert(1)" }},
		{"a time before 1970", "createdAt", func(job map[string]any) { job["createdAt"] = -1 }},
		{"a time the table cannot hold", "createdAt", func(job map[string]any) { job["createdAt"] = 900000000000000000 }},
		{"a time on the last day there is", "createdAt", func(job map[string]any) { job["createdAt"] = 253402257600000 }},
		{"an address too long to keep", "hostedUrl", func(job map[string]any) { job["hostedUrl"] = "https://jobs.example.com/" + strings.Repeat("9", 2048) }},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			_, err := Decode(feedWith(t, c.change))
			var invalid *feed.InvalidPostingError
			if !errors.As(err, &invalid) {
				t.Fatalf("Decode error = %v, want an InvalidPostingError", err)
			}
			wantID := id
			if c.check == "id" {
				wantID = ""
			}
			if invalid.Check != c.check || invalid.ID != wantID || invalid.Position != 1 {
				t.Errorf("refused posting %d, id %q, for its %s; want posting 1, id %q, for its %s",
					invalid.Position, invalid.ID, invalid.Check, wantID, c.check)
			}
		})
	}
}
