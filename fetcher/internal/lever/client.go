// Package lever reads one company's job board from Lever's public postings API.
package lever

import (
	"context"
	"net/url"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/posting"
)

const (
	Source = "lever"
	// PublicURL is Lever's main host. A company whose board is on the European
	// one, api.eu.lever.co, answers 404 here.
	PublicURL = "https://api.lever.co"
)

type Client struct {
	BaseURL string
	feed.Getter
}

// Fetch never asks the API for a page, though it has them, by skip and limit. A
// posting added or taken down between two pages moves the rest along, and one
// that fell between the pages would be closed while it is still open. Without a
// limit the API answers the whole list at once.
func (c Client) Fetch(ctx context.Context, board string) ([]posting.Posting, error) {
	body, err := c.Get(ctx, c.BaseURL+"/v0/postings/"+url.PathEscape(board)+"?mode=json")
	if err != nil {
		return nil, err
	}
	return Decode(body)
}
