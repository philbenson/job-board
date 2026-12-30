// Package greenhouse reads one company's job board from Greenhouse's public Job
// Board API.
package greenhouse

import (
	"context"
	"net/url"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/posting"
)

const (
	Source    = "greenhouse"
	PublicURL = "https://boards-api.greenhouse.io"
)

type Client struct {
	BaseURL string
	feed.Getter
}

func (c Client) Fetch(ctx context.Context, board string) ([]posting.Posting, error) {
	body, err := c.Get(ctx, c.BaseURL+"/v1/boards/"+url.PathEscape(board)+"/jobs?content=true")
	if err != nil {
		return nil, err
	}
	return Decode(body)
}
