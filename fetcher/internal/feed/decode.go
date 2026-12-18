package feed

import "github.com/philbenson/job-board/fetcher/internal/posting"

// Postings checks every job a feed lists and returns them as postings. It
// refuses the whole feed when any one fails, so a board is never stored in
// part.
//
// check returns one job as a posting, or names the field that failed its
// check, with the job's id in ExternalID unless the id is what failed.
func Postings[Job any](jobs []Job, check func(Job) (checked posting.Posting, failed string)) ([]posting.Posting, error) {
	postings := make([]posting.Posting, 0, len(jobs))
	for position, job := range jobs {
		checked, failed := check(job)
		if failed != "" {
			return nil, &InvalidPostingError{Position: position + 1, ID: checked.ExternalID, Check: failed}
		}
		postings = append(postings, checked)
	}
	return postings, nil
}
