// Package store is everything the fetcher writes to PostgreSQL and reads from it,
// with the locks that keep two runs apart. The tables are the backend's
// migrations' to create and change; this package only reads and writes rows.
package store

import (
	"cmp"
	"context"
	"errors"
	"time"

	"github.com/jackc/pgx/v5"
	"github.com/jackc/pgx/v5/pgconn"

	"github.com/philbenson/job-board/fetcher/internal/posting"
)

const connectTimeout = 5 * time.Second // a database that is down stops the run promptly instead of hanging it

// Store is one connection, used by one board at a time, and replaced by a new
// one when it closes.
type Store struct {
	config *pgx.ConnConfig
	conn   *pgx.Conn
}

// Connect opens the connection and checks the database answers.
func Connect(ctx context.Context, databaseURL string) (*Store, error) {
	config, err := pgx.ParseConfig(databaseURL)
	if err != nil {
		return nil, err
	}
	config.ConnectTimeout = cmp.Or(config.ConnectTimeout, connectTimeout)
	conn, err := pgx.ConnectConfig(ctx, config)
	if err != nil {
		return nil, err
	}
	return &Store{config: config, conn: conn}, nil
}

// ErrNotMigrated: the database lacks a table or a column the fetcher reads or
// writes, which the backend's migrations create.
var ErrNotMigrated = errors.New("the database is not migrated")

// CheckMigrated returns ErrNotMigrated unless the database has the newest table
// the fetcher uses, so an unmigrated database, or one a migration behind, stops
// the run before any board is tried. The migrations are one line, so the newest
// stands for all before it: a change that makes the fetcher read or write a newer
// table or column names that one here.
func (s *Store) CheckMigrated(ctx context.Context) error {
	var migrated bool
	err := s.conn.QueryRow(ctx, `SELECT to_regclass('settings_boards') IS NOT NULL`).Scan(&migrated)
	if err != nil {
		return err
	}
	if !migrated {
		return ErrNotMigrated
	}
	return nil
}

// reconnect opens a new connection when the current one has closed, as it
// does when the database ends the session or a statement is interrupted, so
// one dropped connection fails at most the board in hand.
func (s *Store) reconnect(ctx context.Context) error {
	if !s.conn.IsClosed() {
		return nil
	}
	conn, err := pgx.ConnectConfig(ctx, s.config)
	if err != nil {
		return err
	}
	s.conn = conn
	return nil
}

func (s *Store) Close(ctx context.Context) error {
	return s.conn.Close(ctx)
}

// boardLockClass is the first key of every board lock the fetcher takes,
// naming the fetcher among the users of PostgreSQL's advisory locks; the second
// key is a hash of the source and board. Two-key locks never collide with
// one-key ones, and whatever else takes two-key locks has a first key of its
// own, as formsLock in forms.go and LOCK_CLASS in
// backend/src/job_board/scoring/batch.py do. Its bytes spell "FETC".
const boardLockClass int32 = 0x46455443

// ErrLocked: another session holds the lock, so another run is fetching the
// board, or reading forms.
var ErrLocked = errors.New("another run holds the lock")

// errLockLost: the connection that took the lock has closed, and the lock went
// with it.
var errLockLost = errors.New("the connection holding the lock has closed")

// ErrNotHeld: the session asked to release a lock did not hold it, so another run
// may have been at the same work.
var ErrNotHeld = errors.New("the session asked to release the lock did not hold it")

// BoardLock is one board's advisory lock, held by the session that took it.
type BoardLock struct {
	conn          *pgx.Conn
	source, board string
}

// LockBoard takes a board's lock without waiting, reconnecting first if the
// connection has closed. It returns ErrLocked when another session holds the
// lock.
//
// Invariant: a board is fetched and written by at most one run at a time.
// The lock is taken before the fetch, so two runs cannot store their feeds in
// an order other than the one they read them in.
func (s *Store) LockBoard(ctx context.Context, source, board string) (*BoardLock, error) {
	if err := s.reconnect(ctx); err != nil {
		return nil, err
	}
	var locked bool
	if err := s.conn.QueryRow(ctx, "SELECT pg_try_advisory_lock($1::int4, "+boardLockKey+")",
		boardLockClass, source, board).Scan(&locked); err != nil {
		return nil, err
	}
	if !locked {
		return nil, ErrLocked
	}
	return &BoardLock{conn: s.conn, source: source, board: board}, nil
}

// boardLockKey is the lock's second key, computed in SQL from the source ($2)
// and the board ($3).
const boardLockKey = "hashtext($2::text || ':' || $3::text)"

// holds reports whether the lock is still held by the connection in use.
func (s *Store) holds(lock *BoardLock) bool {
	return lock.conn == s.conn && !lock.conn.IsClosed()
}

// Unlock releases a board's lock, by the rules of release.
func (s *Store) Unlock(ctx context.Context, lock *BoardLock) error {
	return release(ctx, lock.conn, "$1::int4, "+boardLockKey, boardLockClass, lock.source, lock.board)
}

// release lets go of the lock with this key, on the connection that took it. A
// lock whose connection has closed went with its session, so there is nothing to
// release then.
//
// It returns ErrNotHeld when the session did not hold the lock, as happens behind
// a pooler that shares sessions between its clients. The connection is closed
// then, so that whatever else the session holds ends with it.
func release(ctx context.Context, conn *pgx.Conn, key string, arguments ...any) error {
	if conn.IsClosed() {
		return nil
	}
	var held bool
	if err := conn.QueryRow(ctx, "SELECT pg_advisory_unlock("+key+")", arguments...).Scan(&held); err != nil {
		return err
	}
	if !held {
		_ = conn.Close(ctx) // closed whatever it returns
		return ErrNotHeld
	}
	return nil
}

// Listing is what a source's feed leaves out, and so what a posting missing
// from it means. Its zero value says neither, and WriteBoard refuses it, so a
// new source cannot close postings by a rule nobody chose for it.
type Listing int

const (
	// EveryOpen feeds list every open posting on the board, so one that is
	// missing has closed.
	EveryOpen Listing = iota + 1
	// RecentOnly feeds list only the newest postings, so one that is missing may
	// still be open. The source is asked about each, and its answers decide.
	RecentOnly
)

// Reading is everything one fetch of a board learned.
type Reading struct {
	Lists    Listing
	Postings []posting.Posting
	// Answers is what a RecentOnly source said of the postings OpenUnlisted
	// named, by external id. It may be empty there but not nil: a nil one means
	// the source was never asked, and the write is refused.
	Answers map[string]posting.Status
}

var (
	errNoListing  = errors.New("the source does not say whether its feed lists every open posting")
	errNeverAsked = errors.New("the source lists only recent postings and was not asked about the rest")
)

// Counts is what one write of a board did: the open postings the source
// vouched for, in its feed or by an answer, postings stored for the first
// time, and open postings closed. A posting reopened is seen, not new.
type Counts struct {
	Seen, New, Closed int
}

// Every timestamp below is now(), the transaction's start time, so one write
// stamps all its rows alike and a row's first_seen_at or last_seen_at equal to
// now() marks it as inserted or seen by this write.
const (
	// A description is set only when it changed, since PostgreSQL otherwise
	// stores the whole of it again at every run: it compares nothing itself. A
	// date of publishing still to come would put its posting above every other
	// for as long as it lay ahead, so the day the posting was first seen stands
	// in for it.
	upsertPosting = `
		INSERT INTO postings (source, board, external_id, title, company_name, location, url,
		                      content_html, first_published_at, source_updated_at, pay_summary, workplace,
		                      source_level, expires_at, first_seen_at, last_seen_at)
		VALUES ($1, $2, $3, $4, $5, $6, $7, $8,
		        CASE WHEN $9::timestamptz > now() THEN now() ELSE $9 END, $10, $11, $12, $13, $14, now(), now())
		ON CONFLICT (source, board, external_id) DO UPDATE SET
			title = excluded.title,
			company_name = excluded.company_name,
			location = excluded.location,
			url = excluded.url,
			content_html = CASE WHEN postings.content_html IS DISTINCT FROM excluded.content_html
			                    THEN excluded.content_html ELSE postings.content_html END,
			first_published_at = CASE WHEN $9::timestamptz > now() THEN postings.first_seen_at ELSE $9 END,
			source_updated_at = excluded.source_updated_at,
			pay_summary = excluded.pay_summary,
			workplace = excluded.workplace,
			source_level = excluded.source_level,
			expires_at = excluded.expires_at,
			last_seen_at = excluded.last_seen_at,
			closed_at = NULL`
	countWritten = `
		SELECT count(*) FILTER (WHERE last_seen_at = now()), count(*) FILTER (WHERE first_seen_at = now())
		FROM postings WHERE source = $1 AND board = $2`
	closeUnseen = `
		UPDATE postings SET closed_at = now()
		WHERE source = $1 AND board = $2 AND closed_at IS NULL AND last_seen_at <> now()`
	vouchFor = `
		UPDATE postings SET last_seen_at = now()
		WHERE source = $1 AND board = $2 AND closed_at IS NULL AND external_id = ANY ($3::text[])`
	closeAnswered = `
		UPDATE postings SET closed_at = now()
		WHERE source = $1 AND board = $2 AND closed_at IS NULL
		  AND (external_id = ANY ($3::text[]) OR expires_at <= now()
		       OR (external_id = ANY ($4::text[]) AND last_seen_at <= now() - make_interval(secs => $5)
		           AND EXISTS (
		               SELECT FROM fetch_runs
		               WHERE fetch_runs.source = $1 AND fetch_runs.board = $2
		                 AND fetch_runs.outcome <> $6 AND fetch_runs.started_at > postings.last_seen_at)))`
)

// unknownAfter is how long a posting its source no longer knows stays open at
// least, after the source last said it was. The answer may be a passing fault,
// so one alone closes nothing, however long ago that was: after days in which
// no pass finished, every posting the feed left out is past this limit, and the
// first answers back are the likeliest to be wrong. So closeAnswered also asks
// for an earlier pass that finished since and did not confirm the posting,
// which is one whose answer was Unknown too. The pass being written reads as
// failed until RecordRun finishes it, so it never counts itself.
//
// A post deleted at the source would stay open for ever without this rule.
const unknownAfter = 3 * 24 * time.Hour

// OpenUnlisted is the external ids of the board's open postings a RecentOnly
// feed left out, which the source is then asked about. One whose expiry has
// passed is not among them: WriteBoard closes it whatever the answer.
func (s *Store) OpenUnlisted(ctx context.Context, lock *BoardLock, listed []posting.Posting) ([]string, error) {
	if !s.holds(lock) {
		return nil, errLockLost
	}
	ids := make([]string, len(listed)) // never nil, which PostgreSQL would read as NULL
	for i, p := range listed {
		ids[i] = p.ExternalID
	}
	rows, err := lock.conn.Query(ctx, `
		SELECT external_id FROM postings
		WHERE source = $1 AND board = $2 AND closed_at IS NULL
		  AND (expires_at IS NULL OR expires_at > now()) AND external_id <> ALL ($3::text[])
		ORDER BY external_id`, lock.source, lock.board, ids)
	if err != nil {
		return nil, err
	}
	return pgx.CollectRows(rows, pgx.RowTo[string])
}

// WriteBoard stores what one fetch learned of a board in one transaction:
// every posting in the feed is inserted or brought up to date and marked open,
// and open postings of the board are closed as its kind of feed allows.
//
//   - An EveryOpen feed closes each open posting it no longer lists.
//   - A RecentOnly feed closes nothing by leaving it out. A posting closes when
//     the source answers Closed, when its expiry has passed, or when the source
//     answers Unknown, last said it was open unknownAfter ago or longer, and
//     answered Unknown in an earlier finished pass since. An answer of Open
//     counts as having seen the posting.
//
// Invariant: each board is written whole or not at all. Any failure, or ctx
// ending, rolls the whole write back.
//
// It writes only through the connection that holds the board's lock, and
// never reconnects: once that connection has closed, the lock is gone and the
// write fails.
//
// Invariant: writing the same feed again adds no row and changes nothing but
// last_seen_at.
func (s *Store) WriteBoard(ctx context.Context, lock *BoardLock, reading Reading) (Counts, error) {
	if !s.holds(lock) {
		return Counts{}, errLockLost
	}
	switch {
	case reading.Lists != EveryOpen && reading.Lists != RecentOnly:
		return Counts{}, errNoListing
	case reading.Lists == RecentOnly && reading.Answers == nil:
		return Counts{}, errNeverAsked
	}
	source, board := lock.source, lock.board
	answered := map[posting.Status][]string{}
	for id, status := range reading.Answers {
		answered[status] = append(answered[status], id)
	}
	var counts Counts
	err := pgx.BeginFunc(ctx, lock.conn, func(tx pgx.Tx) error {
		batch := &pgx.Batch{}
		for _, p := range reading.Postings {
			batch.Queue(upsertPosting, source, board, p.ExternalID, p.Title, nullIfEmpty(p.CompanyName),
				nullIfEmpty(p.Location), p.URL, nullIfEmpty(p.ContentHTML), p.FirstPublishedAt, p.SourceUpdatedAt,
				nullIfEmpty(p.PaySummary), nullIfEmpty(string(p.Workplace)), nullIfEmpty(p.SourceLevel), p.ExpiresAt)
		}
		if err := tx.SendBatch(ctx, batch).Close(); err != nil {
			return err
		}
		if reading.Lists == RecentOnly {
			if _, err := tx.Exec(ctx, vouchFor, source, board, answered[posting.Open]); err != nil {
				return err
			}
		}
		if err := tx.QueryRow(ctx, countWritten, source, board).Scan(&counts.Seen, &counts.New); err != nil {
			return err
		}
		var closed pgconn.CommandTag
		var err error
		if reading.Lists == RecentOnly {
			closed, err = tx.Exec(ctx, closeAnswered, source, board,
				answered[posting.Closed], answered[posting.Unknown], unknownAfter.Seconds(), string(Failed))
		} else {
			closed, err = tx.Exec(ctx, closeUnseen, source, board)
		}
		if err != nil {
			return err
		}
		counts.Closed = int(closed.RowsAffected())
		return nil
	})
	if err != nil {
		return Counts{}, err
	}
	return counts, nil
}

// Outcome is how a fetch of one board ended.
type Outcome string

const (
	Succeeded Outcome = "succeeded"
	Empty     Outcome = "empty" // fetched and stored, and the source named no open posting at all
	Failed    Outcome = "failed"
)

// The two failure codes StartRun writes or reads; package run says what each
// means and has the rest.
const (
	FailureInterrupted = "interrupted"
	FailureLocked      = "locked"
)

// Run is the record of one attempt to fetch one board.
type Run struct {
	ID                    int64 // the row StartRun wrote, for RecordRun to finish; zero when it wrote none
	Source, Board         string
	StartedAt, FinishedAt time.Time
	Outcome               Outcome
	Counts                Counts
	Failure               string // a short code naming what failed; empty unless the run failed
}

// ErrTooSoon: the board's last attempt started too recently for another, so
// this one was not made.
var ErrTooSoon = errors.New("the board's last attempt started too recently")

// StartRun records that an attempt on a locked board is starting, unless one
// that asked the source started less than every ago, and then it returns
// ErrTooSoon and writes nothing.
//
// Invariant: two attempts that ask the source start at least every apart,
// however the first ended and whoever makes the second. The row is written
// before the source is asked, and reads as a run that failed with interrupted
// until RecordRun finishes it, so a process killed halfway still holds the
// next one back. The board's lock keeps two starts from both passing the
// check, and both times are the database's, so machines whose clocks differ
// agree on the gap.
//
// An attempt refused for the lock asked the source nothing and does not count.
func (s *Store) StartRun(ctx context.Context, lock *BoardLock, every time.Duration) (int64, error) {
	if !s.holds(lock) {
		return 0, errLockLost
	}
	var id int64
	err := lock.conn.QueryRow(ctx, `
		INSERT INTO fetch_runs (source, board, started_at, finished_at, outcome, failure)
		SELECT $1, $2, now(), now(), $3, $4
		WHERE NOT EXISTS (
			SELECT FROM fetch_runs
			WHERE source = $1 AND board = $2 AND started_at > now() - make_interval(secs => $5)
			  AND failure IS DISTINCT FROM $6)
		RETURNING id`,
		lock.source, lock.board, string(Failed), FailureInterrupted, every.Seconds(), FailureLocked).Scan(&id)
	if errors.Is(err, pgx.ErrNoRows) {
		return 0, ErrTooSoon
	}
	return id, err
}

// RecordRun writes one fetch_runs row, or finishes the one StartRun wrote, in
// its own statement, so a failed board's record survives that board's
// rolled-back write. It reconnects first if the connection has closed, so a
// write that lost its connection is still recorded.
func (s *Store) RecordRun(ctx context.Context, run Run) error {
	if err := s.reconnect(ctx); err != nil {
		return err
	}
	if run.ID != 0 {
		// Its start is the database's time, so its end is too.
		_, err := s.conn.Exec(ctx, `
			UPDATE fetch_runs SET finished_at = now(), outcome = $2, postings_seen = $3, postings_new = $4,
			                      postings_closed = $5, failure = $6
			WHERE id = $1`,
			run.ID, string(run.Outcome), run.Counts.Seen, run.Counts.New, run.Counts.Closed, nullIfEmpty(run.Failure))
		return err
	}
	_, err := s.conn.Exec(ctx, `
		INSERT INTO fetch_runs (source, board, started_at, finished_at, outcome,
		                        postings_seen, postings_new, postings_closed, failure)
		VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9)`,
		run.Source, run.Board, run.StartedAt, run.FinishedAt, string(run.Outcome),
		run.Counts.Seen, run.Counts.New, run.Counts.Closed, nullIfEmpty(run.Failure))
	return err
}

// nullIfEmpty stores an absent optional text as NULL rather than as an empty string.
func nullIfEmpty(value string) *string {
	if value == "" {
		return nil
	}
	return &value
}
