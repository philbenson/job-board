package ashby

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

const id = "7d20e6b4-0000-4000-8000-000000000009"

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
		"id":              id,
		"title":           "Field Recordist",
		"location":        "Toronto",
		"publishedAt":     "2026-10-05T14:30:00.123+00:00",
		"isListed":        true,
		"jobUrl":          "https://jobs.example.com/quillfeather/" + id,
		"descriptionHtml": "<p>Hello</p>",
	}
	change(job)
	body, err := json.Marshal(map[string]any{"apiVersion": "1", "jobs": []any{job}})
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

// mustTime parses as the decoder does, so that the two times hold the same zone.
func mustTime(t *testing.T, value string) *time.Time {
	t.Helper()
	parsed, err := time.Parse(time.RFC3339, value)
	if err != nil {
		t.Fatal(err)
	}
	return &parsed
}

func TestDecodeReadsTheListedJobsOfTheFixtureIntoTypedPostings(t *testing.T) {
	postings, err := Decode(readFixture(t))
	if err != nil {
		t.Fatalf("Decode: %v", err)
	}
	want := []posting.Posting{
		{
			ExternalID:       "7d20e6b4-0000-4000-8000-000000000001",
			Title:            "Field Recordist",
			Location:         "Toronto; Remote, Canada",
			URL:              "https://jobs.example.com/quillfeather/7d20e6b4-0000-4000-8000-000000000001",
			ContentHTML:      "<h2>About the role</h2><p>Record warblers &amp; wrens at dawn.</p>",
			FirstPublishedAt: mustTime(t, "2026-10-05T14:30:00.123+00:00"),
			PaySummary:       "CA$81K – CA$87K • Offers Equity",
			Workplace:        posting.Hybrid,
		},
		{
			ExternalID:       "7d20e6b4-0000-4000-8000-000000000002",
			Title:            "Archivist",
			Location:         "Halifax",
			URL:              "https://jobs.example.com/quillfeather/7d20e6b4-0000-4000-8000-000000000002",
			ContentHTML:      "<p>Label ten thousand tapes.</p>",
			FirstPublishedAt: mustTime(t, "2026-10-19T09:00:00.000+00:00"),
			Workplace:        posting.OnSite,
		},
	}
	if !reflect.DeepEqual(postings, want) {
		t.Errorf("decoded:\n got %+v\nwant %+v", postings, want)
	}
}

func TestDecodeLeavesAbsentOptionalFieldsEmpty(t *testing.T) {
	got := decodeOne(t, func(job map[string]any) {
		delete(job, "isListed")
		delete(job, "descriptionHtml")
		job["location"] = nil
		job["publishedAt"] = nil
		job["compensation"] = nil
	})
	want := posting.Posting{ExternalID: id, Title: "Field Recordist", URL: "https://jobs.example.com/quillfeather/" + id}
	if !reflect.DeepEqual(got, want) {
		t.Errorf("decoded %+v, want %+v", got, want)
	}
}

func TestDecodeStripsTheNULCharacterFromEveryTextField(t *testing.T) {
	got := decodeOne(t, func(job map[string]any) {
		job["title"] = "Field\x00 Recordist\x00"
		job["location"] = "\x00Toronto"
		job["secondaryLocations"] = []any{map[string]any{"location": "Hali\x00fax"}}
		job["jobUrl"] = "https://jobs.example.com/quill\x00feather/9"
		job["descriptionHtml"] = "<p>Hel\x00lo</p>"
		job["compensation"] = map[string]any{"compensationTierSummary": "$81\x00K"}
	})
	if got.Title != "Field Recordist" || got.Location != "Toronto; Halifax" || got.PaySummary != "$81K" ||
		got.URL != "https://jobs.example.com/quillfeather/9" || got.ContentHTML != "<p>Hello</p>" {
		t.Errorf("decoded %+v, want every text field without the NUL character", got)
	}
}

func TestDecodeKeepsEachShortTextShortAndOnOneLine(t *testing.T) {
	long := "Field\nRecordist\u202e " + strings.Repeat("é", 1000)
	want := "Field Recordist " + strings.Repeat("é", 484)
	got := decodeOne(t, func(job map[string]any) {
		job["title"], job["location"] = long, long
		job["secondaryLocations"] = []any{map[string]any{"location": "Halifax"}}
		job["compensation"] = map[string]any{"compensationTierSummary": long}
	})
	if got.Title != want || got.Location != want+"; Halifax" || got.PaySummary != want {
		t.Errorf("decoded %+v, want 500 characters of each on one line", got)
	}
}

func TestDecodeReadsTheWorkplace(t *testing.T) {
	for said, want := range map[string]posting.Workplace{
		"Remote": posting.Remote, "Hybrid": posting.Hybrid, "OnSite": posting.OnSite, "InATree": posting.NotSaid,
	} {
		got := decodeOne(t, func(job map[string]any) { job["workplaceType"], job["isRemote"] = said, true })
		if got.Workplace != want {
			t.Errorf("workplaceType %q is %q, want %q", said, got.Workplace, want)
		}
	}
}

func TestDecodeAcceptsABoardWithNoPostings(t *testing.T) {
	if postings, err := Decode([]byte(`{"apiVersion": "1", "jobs": []}`)); err != nil || len(postings) != 0 {
		t.Errorf("Decode gave %d postings and error %v, want none", len(postings), err)
	}
}

func TestDecodeRefusesWhatIsNotTheFeed(t *testing.T) {
	cases := map[string][]byte{
		"malformed JSON":         []byte(`{"jobs": [`),
		"no jobs list":           []byte(`{"apiVersion": "1"}`),
		"a null jobs list":       []byte(`{"jobs": null}`),
		"not an object":          []byte(`[]`),
		"trailing data":          []byte(`{"jobs": []} {}`),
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
		{"no title", "title", func(job map[string]any) { delete(job, "title") }},
		{"a blank title", "title", func(job map[string]any) { job["title"] = " \x00 " }},
		{"no URL", "jobUrl", func(job map[string]any) { delete(job, "jobUrl") }},
		{"a script URL", "jobUrl", func(job map[string]any) { job["jobUrl"] = "javascript:alert(1)" }},
		{"a time that is not one", "publishedAt", func(job map[string]any) { job["publishedAt"] = "last Tuesday" }},
		{"a time past the last year there is", "publishedAt", func(job map[string]any) { job["publishedAt"] = "9999-12-31T23:59:59-05:00" }},
		{"a time before the first year there is", "publishedAt", func(job map[string]any) { job["publishedAt"] = "0001-01-01T00:00:00+01:00" }},
		{"an address too long to keep", "jobUrl", func(job map[string]any) { job["jobUrl"] = "https://jobs.example.com/" + strings.Repeat("9", 2048) }},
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
