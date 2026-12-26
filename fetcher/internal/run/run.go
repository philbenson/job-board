// Package run is one run over every source. It reads the boards of the settings
// and those that only pasted links name, stores the postings of each and records
// the attempt. It closes the postings of a board whose last link went and those
// that have expired, and it reads the application forms that are due.
package run

import (
	"context"
	"errors"
	"log/slog"
	"net"
	"net/http"
	"time"

	"github.com/jackc/pgx/v5/pgconn"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/form"
	"github.com/philbenson/job-board/fetcher/internal/posting"
	"github.com/philbenson/job-board/fetcher/internal/store"
)

// The failure codes recorded in fetch_runs.failure: short and fixed, never an
// error's text, which can carry a URL or a server's message. The log line
// adds a safe detail beside some of them; see detail.
const (
	FailureRequest        = "request"                // the request failed or timed out
	FailureStatus         = "status"                 // the board answered with a status other than 200
	FailureTooLarge       = "too-large"              // the answer was over the size cap
	FailureDecode         = "decode"                 // the answer was not the feed's JSON
	FailureInvalidPosting = "invalid-posting"        // a posting failed a check
	FailureTooManyPages   = "too-many-pages"         // the feed had another page at the cap on them
	FailureDatabase       = "database"               // the board could not be stored
	FailureInterrupted    = store.FailureInterrupted // the run was interrupted while the board was fetched or written
	FailureLocked         = store.FailureLocked      // another run was fetching the board, so this one did not
)

// Long enough to reconnect and run one short statement on a healthy database.
// A board's record, the closing of what has expired, and the release of a lock
// each have a context of their own, cut loose from the run's. So they happen after
// an interrupt too, the first two through a new connection if the old one closed;
// this bounds how long the interrupt waits for each.
const recordTimeout = 5 * time.Second

// Feed fetches one board of one source whole: every open posting on it,
// checked, or an error and nothing. The error is one of package feed's, which
// is how the runner tells a board that failed from a database that did.
type Feed interface {
	Fetch(ctx context.Context, board string) ([]posting.Posting, error)
}

// Statuses asks a source whose feed lists only its newest postings which of the
// others are still open: an answer for every id, or an error and nothing.
type Statuses interface {
	Statuses(ctx context.Context, ids []string) (map[string]posting.Status, error)
}

// Forms reads one posting's application form: the written answers it asks for, or
// nil for a form that is unknown. The error is one of package feed's. A source
// with a reader of forms says when each posting last changed, since that is what
// has a form read again.
type Forms interface {
	Form(ctx context.Context, board, externalID string) (*form.Counts, error)
}

// Source is one source to read and the boards to read from it, in order.
type Source struct {
	Name   string // as the postings and fetch_runs tables name it
	Feed   Feed
	Status Statuses      // for a feed that lists only its newest postings; nil for any other
	Lists  store.Listing // what a posting missing from the feed means; the store refuses a source that does not say
	Every  time.Duration // the shortest time the source allows between two starts; zero when it sets none
	Forms  Forms         // for a source that publishes its application forms; nil for any other
	Boards []string
}

// Runner fetches boards into Store and logs one line per board, then reads forms
// and logs one line per source.
type Runner struct {
	Store *store.Store
	Log   *slog.Logger

	betweenForms time.Duration  // zero, outside the tests, means betweenForms
	lockNotHeld  bool           // the run now under way released a lock it did not hold
	refusals     map[string]int // of each source in the run now under way: how many boards in a row it answered with 429
	timeouts     map[string]int // and how many in a row it kept waiting until the request was given up
}

// Boards fetches every board in turn, source by source in the order given,
// then the boards that only links people pasted name, and reports whether the
// run succeeded: every board of the settings was read, or left alone because its
// source had been asked enough, and nothing of the run's own went wrong. A board
// only a link names may fail without failing the run, because anyone can paste a
// link to a board that will never answer. Sources must hold every source a link
// can name, with no boards if the settings name none on it.
//
// Invariant: one board failing never stops another, on its source or the next,
// and a dropped database connection fails at most the board in hand. The one
// exception is a source that answers two of its boards in a row with 429, too
// many requests, or leaves three in a row without an answer until the request is
// given up: it is asked for no other board and no form in this run. It may count
// requests over all its boards, and a source that is down would use up the run's
// time, half a minute a board. One such board is not enough, since a board that
// is always like that would keep the boards after it from ever being read. Each
// board is written whole or not at all, and each attempt is recorded in
// fetch_runs whether it succeeded or not. Once ctx ends, the board in hand rolls
// back and is recorded as failed with the code interrupted, and no further board
// is started.
//
// A board that lists nothing succeeds, with the outcome empty. One left alone
// was not attempted, so it has a line in the log and no row in fetch_runs.
//
// The boards of the settings are recorded before any is read, and a board that
// only links name is taken off that record before it is read. The backend shows
// and rates a board's postings for everybody while the record has it, and
// otherwise only for the people whose links name it. A run that cannot take
// boards off reads none that only links name, and either failure fails the run.
//
// A board a link names is read like any other, so every posting on it is
// stored, not only the one pasted. Once its last link is removed no run reads it
// again, so its open postings are closed here: before any linked board is read,
// so that a run whose time ends among those has closed them already.
//
// The links are read once the settings' boards have been, which can take
// minutes, so that one removed meanwhile counts. If they cannot be read, the run
// fails and nothing is closed on their account.
//
// Then, however the rest went, every open posting whose expiry has passed is
// closed, whether or not this run read its board.
//
// Last of all come the application forms of the open postings, so that a slow
// form never costs a board its reading. Only the database can fail the run there.
//
// A lock the run turns out not to have held when it lets go of it fails the run.
func (r *Runner) Boards(ctx context.Context, sources ...Source) bool {
	r.lockNotHeld = false
	r.refusals, r.timeouts = map[string]int{}, map[string]int{}
	allSucceeded := r.everyBoard(ctx, sources)
	allSucceeded = r.closeExpired(ctx) && allSucceeded
	allSucceeded = r.forms(ctx, sources) && allSucceeded
	return allSucceeded && !r.lockNotHeld
}

// everyBoard is Boards without its last two steps.
func (r *Runner) everyBoard(ctx context.Context, sources []Source) bool {
	allSucceeded := r.recordSettings(ctx, sources)
	for _, source := range sources {
		for _, board := range source.Boards {
			if ended := r.boardOrSkip(ctx, source, board, false); ended != read && ended != heldBack {
				allSucceeded = false
			}
		}
	}
	linked, err := r.Store.LinkedBoards(ctx)
	if err != nil {
		r.problem(ctx, "links not read", err)
		return false
	}
	if !r.closeLeftBoards(ctx, sources) {
		allSucceeded = false
	}
	if !r.linkedBoards(ctx, sources, linked) {
		allSucceeded = false
	}
	return allSucceeded
}

// recordSettings records the boards of the settings and reports whether it could.
func (r *Runner) recordSettings(ctx context.Context, sources []Source) bool {
	for _, source := range sources {
		if len(source.Boards) == 0 {
			continue
		}
		if err := r.Store.AddSettingsBoards(ctx, source.Name, source.Boards); err != nil {
			r.problem(ctx, "boards of the settings not recorded", err, "source", source.Name)
			return false
		}
	}
	return true
}

// closeExpired closes what has expired and reports whether it could. Like a
// board's record it has a context of its own, so that a run that was
// interrupted, or whose time ended, closes them too.
func (r *Runner) closeExpired(ctx context.Context) bool {
	ctx = context.WithoutCancel(ctx)
	closeCtx, cancel := context.WithTimeout(ctx, recordTimeout)
	defer cancel()
	closed, err := r.Store.CloseExpired(closeCtx)
	if err != nil {
		r.problem(ctx, "expired postings not closed", err)
		return false
	}
	if closed > 0 {
		r.Log.Info("expired postings closed", "closed", closed)
	}
	return true
}

// result is what came of one board in a run.
type result int

const (
	read        result = iota // fetched, stored and recorded
	boardFailed               // the board did not give a usable answer, or another run holds it
	runFailed                 // the database failed, or the run was interrupted at this board
	skipped                   // not tried: the run was interrupted before this board, or the fetcher knows no such source
	heldBack                  // not asked, because its source had been asked too recently or too much
)

// boardOrSkip is board, unless the run was interrupted before it or its source
// has had enough.
func (r *Runner) boardOrSkip(ctx context.Context, source Source, board string, linked bool) result {
	if ctx.Err() != nil {
		r.Log.Warn("board not fetched", "source", source.Name, "board", board, "outcome", "skipped", "reason", "interrupted")
		return skipped
	}
	if why := r.leftAlone(source.Name); why != "" {
		r.Log.Warn("board not fetched", "source", source.Name, "board", board, "outcome", "skipped", "reason", why)
		return heldBack
	}
	return r.board(ctx, source, board, linked)
}

// board fetches, stores and records one board. Linked says that only a link
// names it, which makes a failure of the board's own a warning in the log.
func (r *Runner) board(ctx context.Context, source Source, board string, linked bool) result {
	record := store.Run{Source: source.Name, Board: board, StartedAt: time.Now(), Outcome: store.Succeeded}
	lock, err := r.Store.LockBoard(ctx, source.Name, board)
	if err == nil && source.Every > 0 {
		record.ID, err = r.Store.StartRun(ctx, lock, source.Every)
		if errors.Is(err, store.ErrTooSoon) {
			r.unlock(ctx, lock, source.Name, board)
			r.Log.Info("board not fetched", "source", source.Name, "board", board, "outcome", "skipped", "reason", "too-soon")
			return heldBack
		}
	}
	if err == nil {
		record.Counts, err = r.fetchAndWrite(ctx, lock, source, board)
	}
	switch {
	case err != nil:
		record.Outcome, record.Failure = store.Failed, failure(ctx, err)
	case record.Counts.Seen == 0:
		// The source listed nothing and said no other posting is open. A feed
		// that lists every open posting closes them all this way, so it is told
		// apart from a board that was read.
		record.Outcome = store.Empty
	}
	record.FinishedAt = time.Now()
	ended := read
	switch record.Failure {
	case "":
	case FailureDatabase, FailureInterrupted:
		ended = runFailed
	default:
		ended = boardFailed
	}

	// Recorded even when ctx has ended, so an interrupted board leaves its trace.
	recordCtx, cancel := context.WithTimeout(context.WithoutCancel(ctx), recordTimeout)
	defer cancel()
	recorded := r.Store.RecordRun(recordCtx, record) == nil
	if lock != nil {
		r.unlock(ctx, lock, source.Name, board) // after the record
	}

	attributes := []any{"source", source.Name, "board", board, "outcome", record.Outcome}
	if err == nil {
		attributes = append(attributes, "seen", record.Counts.Seen, "new", record.Counts.New, "closed", record.Counts.Closed)
	} else {
		attributes = append(attributes, "failure", record.Failure)
		attributes = append(attributes, detail(record.Failure, err)...)
	}
	if !recorded {
		attributes = append(attributes, "recorded", false)
	}
	level := slog.LevelInfo
	switch {
	case !recorded:
		level = slog.LevelError
	case record.Failure == FailureLocked: // expected while another run is going, but still a board not fetched
		level = slog.LevelWarn
	case ended == boardFailed && linked: // not a board the settings' owner chose, nor one they can take away
		level = slog.LevelWarn
	case record.Outcome == store.Failed:
		level = slog.LevelError
	case record.Outcome == store.Empty:
		level = slog.LevelWarn
	}
	r.Log.Log(ctx, level, "board fetched", attributes...)
	if !recorded {
		return runFailed
	}
	return ended
}

// unlock releases a board's lock, after an interrupt too.
func (r *Runner) unlock(ctx context.Context, lock *store.BoardLock, source, board string) {
	unlockCtx, cancel := context.WithTimeout(context.WithoutCancel(ctx), recordTimeout)
	defer cancel()
	r.released(r.Store.Unlock(unlockCtx, lock), "source", source, "board", board)
}

// released logs a lock whose release gave ErrNotHeld and has it fail the run,
// since the owner hears only of runs that fail. Two runs may have been at the
// same work, and the lock may still be on a session that is no run's, so that
// every later run finds the work locked. After any other error the lock ends with
// the run's connection.
func (r *Runner) released(err error, attributes ...any) {
	if errors.Is(err, store.ErrNotHeld) {
		r.Log.Error("lock not held at its release", attributes...)
		r.lockNotHeld = true
	}
}

// fetchAndWrite fetches one board and stores it while holding its lock, once
// its source has said which of the open postings missing from a recent-only
// feed are still open. A connection that closes after the lock was taken takes
// the lock with it and fails the board.
func (r *Runner) fetchAndWrite(ctx context.Context, lock *store.BoardLock, source Source, board string) (store.Counts, error) {
	postings, err := source.Feed.Fetch(ctx, board)
	r.countAnswer(source.Name, err)
	if err != nil {
		return store.Counts{}, err
	}
	reading := store.Reading{Lists: source.Lists, Postings: postings}
	if source.Status != nil {
		unlisted, err := r.Store.OpenUnlisted(ctx, lock, postings)
		if err != nil {
			return store.Counts{}, err
		}
		if reading.Answers, err = source.Status.Statuses(ctx, unlisted); err != nil {
			return store.Counts{}, err
		}
	}
	return r.Store.WriteBoard(ctx, lock, reading)
}

// Either ends a source for the run: refusalsInARow boards it answered with 429,
// or timeoutsInARow it kept waiting until the request was given up.
const (
	refusalsInARow = 2
	timeoutsInARow = 3
)

// countAnswer counts what a source did when asked for a board, given the error
// of fetching it. An answer sets the timeouts back, and the refusals too unless
// it is one. A request that got no answer leaves the refusals, and counts as a
// timeout only if it took all the time it had: one cut off at once costs none.
func (r *Runner) countAnswer(source string, err error) {
	status := (*feed.StatusError)(nil)
	switch {
	case errors.Is(err, feed.ErrRequest):
		if timedOut(err) {
			r.timeouts[source]++
		}
		return
	case errors.As(err, &status) && status.Code == http.StatusTooManyRequests:
		r.refusals[source]++
	default:
		r.refusals[source] = 0
	}
	r.timeouts[source] = 0
}

// leftAlone says why a source is asked for nothing more in this run, or "" while
// it still is.
func (r *Runner) leftAlone(source string) string {
	switch {
	case r.refusals[source] >= refusalsInARow:
		return "too-many-requests"
	case r.timeouts[source] >= timeoutsInARow:
		return "not-answering"
	}
	return ""
}

// timedOut reports whether a request was given up because its time ran out.
func timedOut(err error) bool {
	var network net.Error
	return errors.Is(err, context.DeadlineExceeded) || (errors.As(err, &network) && network.Timeout())
}

// detail is what the log says beside a failure code to help act on it: the
// status a board answered, the posting and the check it failed, the
// PostgreSQL condition code, or whether a request timed out. None of it is a
// URL, a server's text or a posting's text, which an error's message can
// carry, and fetch_runs keeps the code alone.
func detail(code string, err error) []any {
	var status *feed.StatusError
	var invalid *feed.InvalidPostingError
	var refused *pgconn.PgError
	switch {
	case code == FailureStatus && errors.As(err, &status):
		return []any{"http_status", status.Code}
	case code == FailureInvalidPosting && errors.As(err, &invalid):
		if invalid.ID == "" { // the id itself failed: it is not safe to log, so the place in the list is
			return []any{"position", invalid.Position, "check", invalid.Check}
		}
		return []any{"posting", invalid.ID, "check", invalid.Check}
	case code == FailureDatabase && errors.As(err, &refused):
		return []any{"condition", refused.Code}
	case code == FailureRequest:
		return []any{"timed_out", timedOut(err)}
	}
	return nil
}

// failure is the failure code for an error from fetching or storing a board.
// Once the run's context has ended, the cause is the interrupt, whatever the
// error that followed from it.
func failure(ctx context.Context, err error) string {
	switch {
	case ctx.Err() != nil:
		return FailureInterrupted
	case errors.Is(err, store.ErrLocked):
		return FailureLocked
	case errors.Is(err, feed.ErrRequest):
		return FailureRequest
	case errors.Is(err, feed.ErrStatus):
		return FailureStatus
	case errors.Is(err, feed.ErrTooLarge):
		return FailureTooLarge
	case errors.Is(err, feed.ErrDecode):
		return FailureDecode
	case errors.Is(err, feed.ErrInvalidPosting):
		return FailureInvalidPosting
	case errors.Is(err, feed.ErrTooManyPages):
		return FailureTooManyPages
	default: // every error the feed returns is one of the above, so this one came from the database
		return FailureDatabase
	}
}
