package feed

import (
	"errors"
	"fmt"
)

// The ways asking a source fails, the same for every source. Every error a
// source's client returns is one of these.
var (
	// ErrRequest: no answer arrived, or it was cut off or timed out.
	ErrRequest      = errors.New("the request for the board failed")
	ErrStatus       = errors.New("the board answered with an unexpected status")
	ErrTooLarge     = errors.New("the board's answer is larger than the cap")
	ErrDecode       = errors.New("the answer is not the job board feed")
	ErrTooManyPages = errors.New("the feed has more pages than the cap")
	// ErrInvalidPosting: the body is the feed, but a posting in it fails a check.
	ErrInvalidPosting = errors.New("a posting in the feed is invalid")
)

type StatusError struct {
	Code int
}

func (e *StatusError) Error() string { return fmt.Sprintf("%v: %d", ErrStatus, e.Code) }
func (e *StatusError) Unwrap() error { return ErrStatus }

type InvalidPostingError struct {
	Position int    // where the posting is in the list the source's decoder hands over, from 1
	ID       string // the posting's id, safe to log; empty when the id is what failed
	Check    string // the field that failed, by the source's own name for it
}

func (e *InvalidPostingError) Error() string {
	return fmt.Sprintf("%v: job %d in the list (id %q): its %s fails its check", ErrInvalidPosting, e.Position, e.ID, e.Check)
}

func (e *InvalidPostingError) Unwrap() error { return ErrInvalidPosting }
