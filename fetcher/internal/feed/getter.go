// Package feed is what every source's client shares: asking a public API for one
// answer under the same limits, the ways that can fail, and the checks on what a
// stranger's feed holds.
package feed

import (
	"cmp"
	"context"
	"fmt"
	"io"
	"net/http"
	"time"
)

const (
	UserAgent           = "job-board-fetcher (+https://github.com/philbenson/job-board)"
	DefaultTimeout      = 30 * time.Second // the whole request, body included; a large board is a few megabytes
	DefaultMaxBodyBytes = 64 << 20         // ten times the largest board seen (in November 2026), so a runaway answer cannot exhaust memory
)

// httpClient never follows a redirect: a board that answers with one fails for
// its status. So a renamed board is corrected rather than stored under another
// board's name, and no answer is fetched over plain HTTP from a host other than
// the one asked.
var httpClient = &http.Client{
	CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
}

type Getter struct {
	Timeout      time.Duration // zero means DefaultTimeout
	MaxBodyBytes int64         // zero means DefaultMaxBodyBytes
}

// Get fails on a body over the cap, and never returns a shorter feed. Every error
// it returns is ErrRequest, ErrStatus or ErrTooLarge.
func (g Getter) Get(ctx context.Context, address string) ([]byte, error) {
	ctx, cancel := context.WithTimeout(ctx, cmp.Or(g.Timeout, DefaultTimeout))
	defer cancel()

	request, err := http.NewRequestWithContext(ctx, http.MethodGet, address, nil)
	if err != nil {
		return nil, fmt.Errorf("%w: %w", ErrRequest, err)
	}
	if request.URL.Host == "" {
		return nil, fmt.Errorf("%w: the client was given no address to ask", ErrRequest)
	}
	request.Header.Set("User-Agent", UserAgent)
	request.Header.Set("Accept", "application/json")

	response, err := httpClient.Do(request)
	if err != nil {
		return nil, fmt.Errorf("%w: %w", ErrRequest, err)
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return nil, &StatusError{Code: response.StatusCode}
	}

	limit := cmp.Or(g.MaxBodyBytes, DefaultMaxBodyBytes)
	if response.ContentLength > limit {
		return nil, fmt.Errorf("%w: %d bytes declared", ErrTooLarge, response.ContentLength)
	}
	// One byte past the cap shows that the body is over it.
	body, err := io.ReadAll(io.LimitReader(response.Body, limit+1))
	if err != nil {
		return nil, fmt.Errorf("%w: reading the body: %w", ErrRequest, err)
	}
	if int64(len(body)) > limit {
		return nil, fmt.Errorf("%w: more than %d bytes", ErrTooLarge, limit)
	}
	return body, nil
}
