// Package ashby reads one company's job board from Ashby's public job posting
// API, which needs no key for reading.
package ashby

import (
	"context"
	"net/url"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/posting"
)

const (
	// Source names Ashby in the postings and fetch_runs tables.
	Source    = "ashby"
	PublicURL = "https://api.ashbyhq.com"
)

// Client fetches boards.
type Client struct {
	BaseURL string // the API's scheme and host; with none, nobody is asked
	feed.Getter
}

// Fetch asks once for every posting on board, with their pay, and returns them
// decoded and checked. The API has no pages.
func (c Client) Fetch(ctx context.Context, board string) ([]posting.Posting, error) {
	body, err := c.Get(ctx, c.BaseURL+"/posting-api/job-board/"+url.PathEscape(board)+"?includeCompensation=true")
	if err != nil {
		return nil, err
	}
	return Decode(body)
}
