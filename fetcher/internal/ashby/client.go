// Package ashby reads one company's job board from Ashby's public job posting
// API.
package ashby

import (
	"context"
	"net/url"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/posting"
)

const (
	Source    = "ashby"
	PublicURL = "https://api.ashbyhq.com"
)

type Client struct {
	BaseURL string
	feed.Getter
}

func (c Client) Fetch(ctx context.Context, board string) ([]posting.Posting, error) {
	body, err := c.Get(ctx, c.BaseURL+"/posting-api/job-board/"+url.PathEscape(board)+"?includeCompensation=true")
	if err != nil {
		return nil, err
	}
	return Decode(body)
}
