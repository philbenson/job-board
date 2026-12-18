package greenhouse

import (
	"encoding/json"
	"fmt"
	"html"
	"strconv"
	"time"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/posting"
)

// board is the part of the Job Board API's list of jobs that the fetcher reads;
// every other field is ignored.
type board struct {
	Jobs *[]job `json:"jobs"` // a pointer, so a missing list is told apart from an empty one
}

type job struct {
	ID          int64   `json:"id"` // the job post's id, not internal_job_id
	Title       string  `json:"title"`
	CompanyName *string `json:"company_name"`
	Location    *struct {
		Name string `json:"name"`
	} `json:"location"`
	AbsoluteURL    string  `json:"absolute_url"`
	Content        *string `json:"content"`
	FirstPublished *string `json:"first_published"`
	UpdatedAt      string  `json:"updated_at"`
}

// Decode reads a board's feed and checks every posting in it. An empty list of
// jobs is a board with no open postings, not an error.
func Decode(body []byte) ([]posting.Posting, error) {
	var decoded board
	if err := json.Unmarshal(body, &decoded); err != nil {
		return nil, fmt.Errorf("%w: %v", feed.ErrDecode, err)
	}
	if decoded.Jobs == nil {
		return nil, fmt.Errorf("%w: it has no jobs list", feed.ErrDecode)
	}
	return feed.Postings(*decoded.Jobs, job.posting)
}

// posting is the check feed.Postings makes of each job: the id must be
// positive, the title not empty, the absolute_url an absolute http or https
// URL, and updated_at and any first_published RFC 3339 times.
func (j job) posting() (posting.Posting, string) {
	if j.ID <= 0 {
		return posting.Posting{}, "id"
	}
	checked := posting.Posting{
		ExternalID: strconv.FormatInt(j.ID, 10),
		Title:      feed.Line(j.Title),
		URL:        feed.WithoutNUL(j.AbsoluteURL),
	}
	if checked.Title == "" {
		return checked, "title"
	}
	if !feed.IsWebURL(checked.URL) {
		return checked, "absolute_url"
	}
	updated, err := time.Parse(time.RFC3339, j.UpdatedAt)
	if err != nil {
		return checked, "updated_at"
	}
	checked.SourceUpdatedAt = &updated
	if j.FirstPublished != nil {
		parsed, err := time.Parse(time.RFC3339, *j.FirstPublished)
		if err != nil {
			return checked, "first_published"
		}
		checked.FirstPublishedAt = &parsed
	}
	if j.CompanyName != nil {
		checked.CompanyName = feed.Line(*j.CompanyName)
	}
	if j.Location != nil {
		checked.Location = feed.Line(j.Location.Name)
	}
	if j.Content != nil {
		// The feed escapes its HTML once; unescaping once gives the HTML itself,
		// which is still untrusted.
		checked.ContentHTML = feed.WithoutNUL(html.UnescapeString(*j.Content))
	}
	return checked, ""
}
