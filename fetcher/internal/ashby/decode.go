package ashby

import (
	"encoding/json"
	"fmt"
	"slices"
	"strings"
	"time"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/posting"
)

// board is the part of the API's answer that the fetcher reads; every other
// field is ignored.
type board struct {
	Jobs *[]job `json:"jobs"` // a pointer, so a missing list is told apart from an empty one
}

type job struct {
	ID                 string `json:"id"`
	Title              string `json:"title"`
	Location           string `json:"location"`
	SecondaryLocations []struct {
		Location string `json:"location"`
	} `json:"secondaryLocations"`
	PublishedAt     *string `json:"publishedAt"`
	IsListed        *bool   `json:"isListed"`
	WorkplaceType   string  `json:"workplaceType"` // isRemote is not read: it is true of a hybrid job too
	JobURL          string  `json:"jobUrl"`
	DescriptionHTML string  `json:"descriptionHtml"`
	Compensation    struct {
		Summary string `json:"compensationTierSummary"`
	} `json:"compensation"`
}

// Decode reads a board's feed and checks every posting the board lists. An
// empty list of jobs is a board with no open postings, not an error.
//
// A job whose isListed is false is left out before any check: the feed can
// hold it, but the company keeps it off its own board for people sent the
// link. One taken off the board this way closes like any other.
func Decode(body []byte) ([]posting.Posting, error) {
	var decoded board
	if err := json.Unmarshal(body, &decoded); err != nil {
		return nil, fmt.Errorf("%w: %v", feed.ErrDecode, err)
	}
	if decoded.Jobs == nil {
		return nil, fmt.Errorf("%w: it has no jobs list", feed.ErrDecode)
	}
	listed := slices.DeleteFunc(*decoded.Jobs, func(j job) bool { return j.IsListed != nil && !*j.IsListed })
	return feed.Postings(listed, job.posting)
}

// posting is the check feed.Postings makes of each job: the id must have the
// shape of one, the title not be empty, the jobUrl be an absolute http or
// https URL, and any publishedAt be an RFC 3339 time.
//
// publishedAt is when the job was last published, so one taken down and put
// back looks new. Nothing says when it last changed, nor the company's name.
func (j job) posting() (posting.Posting, string) {
	if !feed.IsTextID(j.ID) {
		return posting.Posting{}, "id"
	}
	places := []string{j.Location}
	for _, secondary := range j.SecondaryLocations {
		places = append(places, secondary.Location)
	}
	checked := posting.Posting{
		ExternalID:  j.ID,
		Title:       feed.Line(j.Title),
		Location:    feed.Places(places...),
		URL:         feed.WithoutNUL(j.JobURL),
		ContentHTML: feed.WithoutNUL(j.DescriptionHTML), // still untrusted
		PaySummary:  feed.Line(j.Compensation.Summary),
		Workplace:   workplace(j.WorkplaceType),
	}
	if checked.Title == "" {
		return checked, "title"
	}
	if !feed.IsWebURL(checked.URL) {
		return checked, "jobUrl"
	}
	if j.PublishedAt != nil {
		published, err := time.Parse(time.RFC3339, *j.PublishedAt)
		if err != nil {
			return checked, "publishedAt"
		}
		checked.FirstPublishedAt = &published
	}
	return checked, ""
}

// workplace reads the API's three words. A word not known here is a workplace
// the source did not say.
func workplace(said string) posting.Workplace {
	switch strings.ToLower(said) {
	case "remote":
		return posting.Remote
	case "hybrid":
		return posting.Hybrid
	case "onsite":
		return posting.OnSite
	default:
		return posting.NotSaid
	}
}
