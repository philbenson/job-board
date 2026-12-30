package feed

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"

	"github.com/philbenson/job-board/fetcher/internal/posting"
)

// List is where a feed's list of jobs is decoded to. It reads one job at a time
// and stops at the first that fails its check, so a long list of bad jobs, small
// as sent but large once read, is never held. That one job has the whole feed
// refused, so a board is never stored in part.
type List[Job any] struct {
	// Check returns one job as a posting, or names the field that failed, with
	// the job's id in ExternalID unless the id is what failed.
	Check func(Job) (checked posting.Posting, failed string)
	// Unlisted, if set, says which jobs to leave out before any check.
	Unlisted func(Job) bool

	postings []posting.Posting
	present  bool
	invalid  *InvalidPostingError
}

// UnmarshalJSON leaves a job that failed its check for Postings to report, so
// that an answer that is not the feed at all is reported as that, and not as a
// bad job.
func (l *List[Job]) UnmarshalJSON(raw []byte) error {
	l.postings, l.present, l.invalid = nil, false, nil
	if string(raw) == "null" {
		return nil
	}
	decoder := json.NewDecoder(bytes.NewReader(raw))
	if start, err := decoder.Token(); err != nil {
		return err
	} else if start != json.Delim('[') {
		return errors.New("the jobs are not a list")
	}
	l.present = true
	for position := 0; decoder.More(); {
		var job Job
		if err := decoder.Decode(&job); err != nil {
			return err
		}
		if l.Unlisted != nil && l.Unlisted(job) {
			continue
		}
		position++
		checked, failed := l.Check(job)
		if failed != "" {
			l.invalid = &InvalidPostingError{Position: position, ID: checked.ExternalID, Check: failed}
			return nil
		}
		l.postings = append(l.postings, checked)
	}
	return nil
}

// Present reports whether the feed had the list, which may be empty.
func (l *List[Job]) Present() bool { return l.present }

// Postings is every job of the list as a posting, or the first that failed its
// check, or ErrDecode for a feed without the list.
func (l *List[Job]) Postings() ([]posting.Posting, error) {
	switch {
	case !l.present:
		return nil, fmt.Errorf("%w: it has no list of jobs", ErrDecode)
	case l.invalid != nil:
		return nil, l.invalid
	}
	return l.postings, nil
}
