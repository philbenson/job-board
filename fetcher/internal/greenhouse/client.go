// Package greenhouse reads one company's job board from Greenhouse's public
// Job Board API, which needs no key for reading.
package greenhouse

import (
	"cmp"
	"context"
	"net/url"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/posting"
)

const (
	// Source names Greenhouse in the postings and fetch_runs tables.
	Source         = "greenhouse"
	DefaultBaseURL = "https://boards-api.greenhouse.io"
)

// Client fetches boards. Its zero value asks Greenhouse itself.
type Client struct {
	BaseURL string // the API's scheme and host; empty means DefaultBaseURL
	feed.Getter
}

// Fetch asks once for every posting on board, with their descriptions, and
// returns them decoded and checked.
func (c Client) Fetch(ctx context.Context, board string) ([]posting.Posting, error) {
	body, err := c.Get(ctx, cmp.Or(c.BaseURL, DefaultBaseURL)+"/v1/boards/"+url.PathEscape(board)+"/jobs?content=true")
	if err != nil {
		return nil, err
	}
	return Decode(body)
}
