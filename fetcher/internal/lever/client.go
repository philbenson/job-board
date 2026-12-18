// Package lever reads one company's job board from Lever's public postings
// API, which needs no key for reading.
package lever

import (
	"cmp"
	"context"
	"net/url"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/posting"
)

const (
	// Source names Lever in the postings and fetch_runs tables.
	Source = "lever"
	// DefaultBaseURL is Lever's main host. A company whose board is on the
	// European one, api.eu.lever.co, answers 404 here, so its fetch fails.
	DefaultBaseURL = "https://api.lever.co"
)

// Client fetches boards. Its zero value asks Lever itself.
type Client struct {
	BaseURL string // the API's scheme and host; empty means DefaultBaseURL
	feed.Getter
}

// Fetch asks once for every posting on board and returns them decoded and
// checked.
//
// The API can page, by skip and limit, and Fetch never asks it to. Pages read
// one after another are not one moment of the board: a posting added or taken
// down between two of them moves the rest along, and one that fell between the
// pages would be closed while it is still open. Without a limit the API
// answers the whole list at once, and an answer past the size cap fails the
// board rather than shortening it.
func (c Client) Fetch(ctx context.Context, board string) ([]posting.Posting, error) {
	body, err := c.Get(ctx, cmp.Or(c.BaseURL, DefaultBaseURL)+"/v0/postings/"+url.PathEscape(board)+"?mode=json")
	if err != nil {
		return nil, err
	}
	return Decode(body)
}
