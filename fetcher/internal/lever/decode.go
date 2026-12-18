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
		Min      json.Number `json:"min"`
		Max      json.Number `json:"max"`
		Currency string      `json:"currency"`
		Interval string      `json:"interval"`
	} `json:"salaryRange"`
	Description string `json:"description"` // HTML, the opening included
	Lists       []struct {
		Text    string `json:"text"`    // plain text
		Content string `json:"content"` // HTML, the items without a list around them
	} `json:"lists"`
	Additional        string `json:"additional"`        // HTML
	SalaryDescription string `json:"salaryDescription"` // HTML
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

// pay is the range in words, "EUR 62000 to 74500.5 per year", the numbers as
// the feed writes them. One bound alone says which it is, and no bound is no
// pay.
func (j job) pay() string {
	lowest, highest := j.SalaryRange.Min.String(), j.SalaryRange.Max.String()
	var before, amount string
	switch {
	case lowest == "" && highest == "":
		return ""
	case lowest == "":
		before, amount = "up to ", highest
	case highest == "":
		before, amount = "from ", lowest
	case lowest == highest:
		amount = lowest
	default:
		amount = lowest + " to " + highest
	}
	// The interval reads "per-year-salary" or "per-hour-wage".
	interval := strings.TrimSuffix(strings.TrimSuffix(j.SalaryRange.Interval, "-salary"), "-wage")
	return before + strings.TrimSpace(j.SalaryRange.Currency+" "+amount) + " " + strings.ReplaceAll(interval, "-", " ")
}

// workplace reads both spellings of on-site: the API's documentation gives
// on-site and its answers say onsite. "unspecified", and a word not known
// here, are a workplace the source did not say.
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
