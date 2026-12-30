package feed

import (
	"errors"
	"fmt"
)

// The ways a board's fetch fails before anything is stored, the same for
// every source. Every error a source's client returns is one of these.
var (
	// ErrRequest: no answer arrived, or it was cut off or timed out.
	ErrRequest = errors.New("the request for the board failed")
	// ErrStatus: the server answered with a status other than 200.
	ErrStatus = errors.New("the board answered with an unexpected status")
	// ErrTooLarge: the body was longer than the cap allows.
	ErrTooLarge = errors.New("the board's answer is larger than the cap")
	// ErrDecode: the body is not in the shape the source documents.
	ErrDecode = errors.New("the answer is not the job board feed")
	// ErrTooManyPages: the feed still had another page at the cap on them.
	ErrTooManyPages = errors.New("the feed has more pages than the cap")
	// ErrInvalidPosting: the body is the feed, but a posting in it fails a check.
	ErrInvalidPosting = errors.New("a posting in the feed is invalid")
)

// StatusError is ErrStatus with the status the board answered.
type StatusError struct {
	Code int
}

func (e *StatusError) Error() string { return fmt.Sprintf("%v: %d", ErrStatus, e.Code) }
func (e *StatusError) Unwrap() error { return ErrStatus }

// InvalidPostingError is ErrInvalidPosting with the posting's id and the
// field whose check it failed.
type InvalidPostingError struct {
	Position int    // where the posting is in the list the source's decoder hands over, from 1
	ID       string // the posting's id, safe to log; empty when the id is what failed
	Check    string // the field that failed, by the source's own name for it
}

func (e *InvalidPostingError) Error() string {
	return fmt.Sprintf("%v: job %d in the list (id %q): its %s fails its check", ErrInvalidPosting, e.Position, e.ID, e.Check)
}

func (e *InvalidPostingError) Unwrap() error { return ErrInvalidPosting }
