package store

import (
	"context"
	"time"

	"github.com/jackc/pgx/v5"

	"github.com/philbenson/job-board/fetcher/internal/form"
)

// formsLock is the key of the lock on reading forms: the bytes of "FORM", and a
// second key of zero. Its first key is another than a board's, so the two never
// meet.
const formsLock = "1179603533, 0"

// FormsLock is the advisory lock on reading application forms, held by the
// session that took it.
type FormsLock struct {
	conn *pgx.Conn
}

// LockForms takes the lock on reading forms without waiting, reconnecting first
// if the connection has closed. It returns ErrLocked when another run has it.
//
// Invariant: one run at a time reads forms, so the pause a run leaves between two
// requests is the pause their source sees.
func (s *Store) LockForms(ctx context.Context) (*FormsLock, error) {
	if err := s.reconnect(ctx); err != nil {
		return nil, err
	}
	var locked bool
	if err := s.conn.QueryRow(ctx, "SELECT pg_try_advisory_lock("+formsLock+")").Scan(&locked); err != nil {
		return nil, err
	}
	if !locked {
		return nil, ErrLocked
	}
	return &FormsLock{conn: s.conn}, nil
}

// UnlockForms releases the lock on reading forms, by the rules of release.
func (s *Store) UnlockForms(ctx context.Context, lock *FormsLock) error {
	return release(ctx, lock.conn, formsLock)
}

// lost reports whether the lock has gone with its connection.
func (s *Store) lost(lock *FormsLock) bool {
	return lock.conn != s.conn || lock.conn.IsClosed()
}

// DueForm is one open posting whose application form is to be asked for.
type DueForm struct {
	PostingID                 int64
	Source, Board, ExternalID string
	// ChangedAt is when the source last changed the posting, as the store had it
	// when the form was found due.
	ChangedAt *time.Time
}

// DueForms is the open postings of sources whose form has never been asked for,
// or was last asked for more than 20 hours ago and not read since the posting
// changed. So a form is read once, again only when its board says the job changed,
// and asked for once a day at most: 20 hours and not 24, so that a run starting a
// little earlier than yesterday's is not a day late.
//
// A source whose forms are read has to say when each posting changed. Without that,
// a form that could not be read looks the same as one that was, and is never asked
// for again.
//
// The forms never asked for come first, then the one last asked for longest ago,
// so forms that fail every day cannot keep the others from their turn. Among those
// never asked for, the postings some person has a rating for go first, which are
// the ones a list shows, then the newest. The id makes the order total.
func (s *Store) DueForms(ctx context.Context, lock *FormsLock, sources []string) ([]DueForm, error) {
	if s.lost(lock) {
		return nil, errLockLost
	}
	rows, err := lock.conn.Query(ctx, `
		SELECT postings.id, source, board, external_id, source_updated_at
		FROM postings LEFT JOIN posting_forms AS form ON form.posting_id = postings.id
		WHERE closed_at IS NULL AND source = ANY ($1::text[])
		  AND (form.posting_id IS NULL
		       OR (asked_at < now() - interval '20 hours' AND read_for IS DISTINCT FROM source_updated_at))
		ORDER BY form.asked_at NULLS FIRST,
		         postings.id NOT IN (SELECT posting_id FROM scores WHERE outcome = 'scored'),
		         first_seen_at DESC, postings.id`, sources)
	if err != nil {
		return nil, err
	}
	return pgx.CollectRows(rows, pgx.RowToStructByPos[DueForm])
}

// StoreForm stores what was read of a form, over anything read before. Counts are
// nil for a form that is unknown. It is stored as read for the posting as it was
// when the form was found due, so one whose board has changed it since is due
// again.
func (s *Store) StoreForm(ctx context.Context, lock *FormsLock, due DueForm, counts *form.Counts) error {
	if s.lost(lock) {
		return errLockLost
	}
	var written, long *int
	if counts != nil {
		written, long = &counts.Written, &counts.Long
	}
	_, err := lock.conn.Exec(ctx, `
		INSERT INTO posting_forms (posting_id, asked_at, read_for, written_answers, long_answers)
		VALUES ($1, now(), $2, $3, $4)
		ON CONFLICT (posting_id) DO UPDATE SET
			asked_at = excluded.asked_at, read_for = excluded.read_for,
			written_answers = excluded.written_answers, long_answers = excluded.long_answers`,
		due.PostingID, due.ChangedAt, written, long)
	return err
}

// FormNotRead records that a form was asked for and not read. What an earlier
// answer said of it stays.
func (s *Store) FormNotRead(ctx context.Context, lock *FormsLock, due DueForm) error {
	if s.lost(lock) {
		return errLockLost
	}
	_, err := lock.conn.Exec(ctx, `
		INSERT INTO posting_forms (posting_id, asked_at) VALUES ($1, now())
		ON CONFLICT (posting_id) DO UPDATE SET asked_at = excluded.asked_at`, due.PostingID)
	return err
}
