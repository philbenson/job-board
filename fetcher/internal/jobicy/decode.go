package jobicy

import (
	"encoding/json"
	"fmt"
	"strconv"
	"strings"
	"time"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/posting"
)

const (
	webAddress = "https://jobicy.com/" // every job's page is on Jobicy's own site, and its terms ask for that link
	maxID      = 9007199254740991      // the largest id Jobicy's status request takes
	noLevel    = "Any"                 // the level of a job Jobicy has no level for
)

// page is the part of one page of the feed that the fetcher reads; every other
// field is ignored.
type page struct {
	Success    bool   `json:"success"`
	Jobs       *[]job `json:"jobs"` // pointers, so a field that is missing is told apart
	HasMore    *bool  `json:"hasMore"`
	NextCursor string `json:"nextCursor"` // null on the last page
}

type job struct {
	ID          int64   `json:"id"`
	Title       string  `json:"jobTitle"`
	CompanyName string  `json:"companyName"` // empty when Jobicy does not have it
	Geo         string  `json:"jobGeo"`
	Level       string  `json:"jobLevel"`
	URL         string  `json:"url"`
	Description string  `json:"jobDescription"` // HTML, escaped no further than JSON needs
	Published   string  `json:"pubDate"`
	Expires     *string `json:"expiryDate"`
	// Raw, so that a bound written another way costs the bound and not the feed.
	SalaryMin json.RawMessage `json:"salaryMin"`
	SalaryMax json.RawMessage `json:"salaryMax"`
	Currency  string          `json:"salaryCurrency"`
	Period    string          `json:"salaryPeriod"`
}

// decodePage reads one page of the feed, checks every job on it, and returns
// the cursor of the next page, or "" on the last one. A page that says there
// is more but not where is refused, since stopping there would take half the
// feed for the whole.
func decodePage(body []byte) (jobs []posting.Posting, next string, err error) {
	var decoded page
	if err := json.Unmarshal(body, &decoded); err != nil {
		return nil, "", fmt.Errorf("%w: %v", feed.ErrDecode, err)
	}
	if !decoded.Success || decoded.Jobs == nil || decoded.HasMore == nil {
		return nil, "", fmt.Errorf("%w: it is not a page of jobs", feed.ErrDecode)
	}
	if *decoded.HasMore {
		if next = decoded.NextCursor; next == "" {
			return nil, "", fmt.Errorf("%w: it has another page and does not say where", feed.ErrDecode)
		}
	}
	jobs, err = feed.Postings(*decoded.Jobs, job.posting)
	return jobs, next, err
}

// posting is the check feed.Postings makes of each job: the id must be one the
// status request takes, the title not empty, the url a page on Jobicy's site,
// and pubDate and any expiryDate RFC 3339 times.
func (j job) posting() (posting.Posting, string) {
	if j.ID <= 0 || j.ID > maxID {
		return posting.Posting{}, "id"
	}
	checked := posting.Posting{
		ExternalID:  strconv.FormatInt(j.ID, 10),
		Title:       feed.Line(j.Title),
		CompanyName: feed.Line(j.CompanyName),
		Location:    feed.Places(strings.Split(j.Geo, ",")...), // "France,  Germany" when there are several
		URL:         feed.WithoutNUL(j.URL),
		ContentHTML: feed.WithoutNUL(j.Description),
		PaySummary:  feed.Line(feed.PayRange(j.SalaryMin, j.SalaryMax, j.Currency, period(j.Period))),
		Workplace:   posting.Remote, // Jobicy lists no other kind
		SourceLevel: level(j.Level),
	}
	if checked.Title == "" {
		return checked, "jobTitle"
	}
	if !strings.HasPrefix(checked.URL, webAddress) || !feed.IsWebURL(checked.URL) {
		return checked, "url"
	}
	published, err := time.Parse(time.RFC3339, j.Published)
	if err != nil {
		return checked, "pubDate"
	}
	checked.FirstPublishedAt = &published
	if j.Expires != nil {
		expires, err := time.Parse(time.RFC3339, *j.Expires)
		if err != nil {
			return checked, "expiryDate"
		}
		checked.ExpiresAt = &expires
	}
	return checked, ""
}

// level is the job's level or levels on one line, "Midweight, Senior", or ""
// when Jobicy has none for it.
func level(said string) string {
	line := strings.Join(strings.Fields(feed.WithoutNUL(said)), " ")
	if line == noLevel {
		return ""
	}
	return line
}

// period is one of Jobicy's pay periods in words; one it does not document
// stands as it is.
func period(said string) string {
	switch said {
	case "yearly":
		return "per year"
	case "monthly":
		return "per month"
	case "hourly":
		return "per hour"
	default:
		return said
	}
}

// statuses is the answer to a status request.
type statuses struct {
	Success bool `json:"success"`
	Jobs    []struct {
		ID     int64  `json:"id"`
		Status string `json:"status"`
	} `json:"jobs"`
}

// words is each status Jobicy answers as the fetcher names it. Jobicy says
// closed of a job that expired or was filled, and unknown of one it no longer
// has or no longer shows, which it asks not to be read as closed.
var words = map[string]posting.Status{"active": posting.Open, "closed": posting.Closed, "unknown": posting.Unknown}

// decodeStatuses reads one status answer, by job id. A status in any other
// word is refused.
func decodeStatuses(body []byte) (map[string]posting.Status, error) {
	var decoded statuses
	if err := json.Unmarshal(body, &decoded); err != nil {
		return nil, fmt.Errorf("%w: %v", feed.ErrDecode, err)
	}
	if !decoded.Success {
		return nil, fmt.Errorf("%w: it is not a list of statuses", feed.ErrDecode)
	}
	answers := make(map[string]posting.Status, len(decoded.Jobs))
	for _, answer := range decoded.Jobs {
		status, known := words[answer.Status]
		if !known {
			return nil, fmt.Errorf("%w: a job's status is none the API documents", feed.ErrDecode)
		}
		answers[strconv.FormatInt(answer.ID, 10)] = status
	}
	return answers, nil
}
