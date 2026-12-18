// Package posting holds the job posting as the fetcher stores it, whichever
// source it came from.
package posting

import "time"

// Posting is one job post read from a source's feed and checked: its ID is
// present, its title non-empty, its URL absolute http or https.
//
// An optional text field the source left out or left empty is the empty
// string, and is stored as NULL.
type Posting struct {
	ExternalID  string // the source's own id for the post, unique within one board
	Title       string
	CompanyName string
	Location    string
	URL         string
	// ContentHTML is the description as the source's HTML: untrusted, so it
	// must be sanitised before any page renders it.
	ContentHTML      string
	FirstPublishedAt *time.Time // nil when the source gives no date
	SourceUpdatedAt  *time.Time // nil when the source does not say
	PaySummary       string     // the pay as the source states it, which is never parsed
	Workplace        Workplace
	SourceLevel      string     // the source's own level tag, such as "Senior"; often wrong, so only ever a hint
	ExpiresAt        *time.Time // when the source says the post expires; nil when it does not say
}

// Workplace is where the source says the work is done. The table takes these
// values and no other.
type Workplace string

const (
	Remote  Workplace = "remote"
	Hybrid  Workplace = "hybrid"
	OnSite  Workplace = "on-site"
	NotSaid Workplace = "" // stored as NULL
)

// Status is what a source answers when asked whether one post is still open.
type Status string

const (
	Open    Status = "open"
	Closed  Status = "closed"
	Unknown Status = "unknown" // the source no longer knows the post, which does not say it closed
)
