package lever

import (
	"encoding/json"
	"fmt"
	"html"
	"strings"
	"time"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/posting"
)

// maxPayWords is how much of a company's own words on pay stands as the pay, in
// characters. The whole of them is in the description.
const maxPayWords = 300

// job is the part of one posting in the API's list that the fetcher reads;
// every other field is ignored.
type job struct {
	ID         string `json:"id"`
	Text       string `json:"text"` // the title
	HostedURL  string `json:"hostedUrl"`
	CreatedAt  *int64 `json:"createdAt"` // milliseconds since 1970
	Categories struct {
		Location     string   `json:"location"`
		AllLocations []string `json:"allLocations"`
	} `json:"categories"`
	WorkplaceType string `json:"workplaceType"`
	SalaryRange   struct {
		Min      json.RawMessage `json:"min"`
		Max      json.RawMessage `json:"max"`
		Currency string          `json:"currency"`
		Interval string          `json:"interval"`
	} `json:"salaryRange"`
	Description string `json:"description"` // HTML, the opening included
	Lists       []struct {
		Text    string `json:"text"`    // plain text
		Content string `json:"content"` // HTML, the items without a list around them
	} `json:"lists"`
	Additional             string `json:"additional"`             // HTML
	SalaryDescription      string `json:"salaryDescription"`      // HTML
	SalaryDescriptionPlain string `json:"salaryDescriptionPlain"` // the same without its tags
}

// Decode reads a board's feed and checks every posting in it. An empty list is
// a board with no open postings, not an error.
func Decode(body []byte) ([]posting.Posting, error) {
	var jobs []job
	if err := json.Unmarshal(body, &jobs); err != nil {
		return nil, fmt.Errorf("%w: %v", feed.ErrDecode, err)
	}
	if jobs == nil {
		return nil, fmt.Errorf("%w: it has no list", feed.ErrDecode)
	}
	return feed.Postings(jobs, job.posting)
}

// posting is the check feed.Postings makes of each job: the id must have the
// shape of one, the title not be empty, the hostedUrl be an absolute http or
// https URL, and any createdAt be a time the table can hold.
//
// createdAt is when the posting was made, which the API gives and no time of
// publishing: a posting drafted long before it was published looks that much
// older than it is. Nothing says when it last changed, nor the company's name.
func (j job) posting() (posting.Posting, string) {
	if !feed.IsTextID(j.ID) {
		return posting.Posting{}, "id"
	}
	checked := posting.Posting{
		ExternalID:  j.ID,
		Title:       feed.Line(j.Text),
		Location:    feed.Places(append([]string{j.Categories.Location}, j.Categories.AllLocations...)...),
		URL:         feed.WithoutNUL(j.HostedURL),
		ContentHTML: feed.WithoutNUL(j.content()),
		PaySummary:  feed.Line(j.pay()),
		Workplace:   workplace(j.WorkplaceType),
	}
	if checked.Title == "" {
		return checked, "text"
	}
	if !feed.IsWebURL(checked.URL) {
		return checked, "hostedUrl"
	}
	if j.CreatedAt != nil {
		created := time.UnixMilli(*j.CreatedAt).UTC()
		if *j.CreatedAt <= 0 || created.Year() > 9999 {
			return checked, "createdAt"
		}
		checked.FirstPublishedAt = &created
	}
	return checked, ""
}

// content is the description's parts as one HTML string, in the order Lever's
// own page shows them. It is still untrusted.
func (j job) content() string {
	var whole strings.Builder
	whole.WriteString(j.Description)
	for _, list := range j.Lists {
		fmt.Fprintf(&whole, "<h3>%s</h3><ul>%s</ul>", html.EscapeString(list.Text), list.Content)
	}
	whole.WriteString(j.Additional)
	whole.WriteString(j.SalaryDescription)
	return whole.String()
}

// pay is the range in words. With no bound it is the start of the company's
// own words on pay, on one line: they also close the description, where a
// reader of a long one may never come to them.
func (j job) pay() string {
	// The interval reads "per-year-salary" or "per-hour-wage".
	interval := strings.TrimSuffix(strings.TrimSuffix(j.SalaryRange.Interval, "-salary"), "-wage")
	period := strings.ReplaceAll(interval, "-", " ")
	if pay := feed.PayRange(j.SalaryRange.Min, j.SalaryRange.Max, j.SalaryRange.Currency, period); pay != "" {
		return pay
	}
	words := []rune(strings.Join(strings.Fields(feed.WithoutNUL(j.SalaryDescriptionPlain)), " "))
	return string(words[:min(len(words), maxPayWords)])
}

// workplace reads both spellings of on-site: the API's documentation gives
// on-site (read on 2026-12-24) and its answers say onsite. "unspecified", and a
// word not known here, are a workplace the source did not say.
func workplace(said string) posting.Workplace {
	switch strings.ToLower(said) {
	case "remote":
		return posting.Remote
	case "hybrid":
		return posting.Hybrid
	case "onsite", "on-site":
		return posting.OnSite
	default:
		return posting.NotSaid
	}
}
