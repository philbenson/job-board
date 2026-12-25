// Package jobicy reads Jobicy's public feed of remote jobs, which other
// employers posted, and asks it which of the jobs seen before are still open.
// Neither needs a key.
//
// Jobicy's terms for the feed (the README of github.com/Jobicy/remote-jobs-api,
// read on 2026-12-24): one pass over it an hour at most and no more than 30
// requests a second, which this package and package sources keep; no pass started
// on the hour, which infra/app/schedules.tf keeps; and each job shown with
// Jobicy's name and a link to its page there, which
// frontend/src/components/SourceCredit.tsx does.
package jobicy

import (
	"cmp"
	"context"
	"errors"
	"fmt"
	"net/url"
	"slices"
	"strconv"
	"strings"
	"time"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/posting"
)

const (
	// Source names Jobicy in the postings and fetch_runs tables.
	Source = "jobicy"
	// Board is the one board Jobicy has here, whichever places are asked for.
	Board          = "jobicy"
	DefaultBaseURL = "https://jobicy.com"
	// BetweenPasses is the shortest time Jobicy allows from one pass to the next.
	BetweenPasses = time.Hour
	// DefaultMaxPages is ten thousand jobs, far more than the week Jobicy lists.
	DefaultMaxPages = 100

	perRequest = 100                   // the most jobs a page gives, and the most ids a status request takes
	pause      = 50 * time.Millisecond // before each request, which keeps a pass under 20 a second
)

// Client reads the jobs Jobicy lists for some places.
type Client struct {
	BaseURL  string   // the API's scheme and host; empty means DefaultBaseURL
	Places   []string // Jobicy's own names of the places, such as "usa"; at least one
	MaxPages int      // zero means DefaultMaxPages
	feed.Getter
}

// Fetch reads every page of the feed, which is its one board whatever name is
// given, and returns the jobs in it, each once, decoded and checked. A page
// that fails fails them all, so a pass is never half a feed. The feed holds a
// week of jobs, newest first, so one that is missing from it may still be open.
//
// A job whose expiry has passed is left out, as if it were not listed.
func (c Client) Fetch(ctx context.Context, _ string) ([]posting.Posting, error) {
	var postings []posting.Posting
	listed := 0
	seen := map[string]bool{}
	query := url.Values{"count": {strconv.Itoa(perRequest)}, "geo": {strings.Join(c.Places, ",")}}
	for range cmp.Or(c.MaxPages, DefaultMaxPages) {
		body, err := c.ask(ctx, "/api/jobs?"+query.Encode())
		if err != nil {
			return nil, err
		}
		jobs, next, err := decodePage(body)
		if err != nil {
			if invalid := (*feed.InvalidPostingError)(nil); errors.As(err, &invalid) {
				invalid.Position += listed // its place in the whole feed, not on its page
			}
			return nil, err
		}
		listed += len(jobs)
		for _, p := range jobs {
			// A job posted while the pages are read moves the rest down, so the
			// last of one page can come again as the first of the next.
			if !seen[p.ExternalID] && (p.ExpiresAt == nil || p.ExpiresAt.After(time.Now())) {
				postings = append(postings, p)
			}
			seen[p.ExternalID] = true
		}
		if next == "" {
			return postings, nil
		}
		query.Set("cursor", next)
	}
	return nil, feed.ErrTooManyPages
}

// Statuses asks Jobicy about jobs by id, a hundred to a request, and returns
// its answer for each. One request that fails, or one id left unanswered,
// fails them all.
func (c Client) Statuses(ctx context.Context, ids []string) (map[string]posting.Status, error) {
	answers := make(map[string]posting.Status, len(ids))
	for some := range slices.Chunk(ids, perRequest) {
		body, err := c.ask(ctx, "/api/jobs/status?"+url.Values{"ids": {strings.Join(some, ",")}}.Encode())
		if err != nil {
			return nil, err
		}
		answered, err := decodeStatuses(body)
		if err != nil {
			return nil, err
		}
		for _, id := range some {
			status, ok := answered[id]
			if !ok {
				return nil, fmt.Errorf("%w: a job asked about has no status", feed.ErrDecode)
			}
			answers[id] = status
		}
	}
	return answers, nil
}

// ask waits its turn and asks once. A refusal, such as a 429 for asking too
// often, is not asked again: it fails the pass, and the next one is at least
// BetweenPasses away.
func (c Client) ask(ctx context.Context, path string) ([]byte, error) {
	select {
	case <-ctx.Done(): // Get then fails at once
	case <-time.After(pause):
	}
	return c.Get(ctx, cmp.Or(c.BaseURL, DefaultBaseURL)+path)
}
