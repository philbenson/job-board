// Package greenhouse reads one company's job board from Greenhouse's public
// Job Board API, which needs no key for reading.
package greenhouse

import (
	"context"
	"net/url"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/posting"
)

const (
	// Source names Greenhouse in the postings and fetch_runs tables.
	Source    = "greenhouse"
	PublicURL = "https://boards-api.greenhouse.io"
)

// Client fetches boards.
type Client struct {
	BaseURL string // the API's scheme and host; with none, nobody is asked
	feed.Getter
}

// Fetch asks once for every posting on board, with their descriptions, and
// returns them decoded and checked.
func (c Client) Fetch(ctx context.Context, board string) ([]posting.Posting, error) {
	body, err := c.Get(ctx, c.BaseURL+"/v1/boards/"+url.PathEscape(board)+"/jobs?content=true")
	if err != nil {
		return nil, err
	}
	return Decode(body)
}
