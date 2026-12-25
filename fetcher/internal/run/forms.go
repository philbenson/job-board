package run

import (
	"cmp"
	"context"
	"errors"
	"log/slog"
	"net/http"
	"time"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/store"
)

// A source that publishes forms answers for one job at a time, so a run asks for
// few and slowly. Greenhouse, the only source that publishes forms, says that
// requests may be limited and not how many (its documentation, read on
// 2026-12-24).
//
// Runs start once a day and are stopped after 15 minutes. The pauses between 300
// forms are two and a half minutes of those, and forms come after every board, so
// they only ever spend what the boards left. After a revision empties
// posting_forms, the forms are read again over as many days as that takes, 300 a
// day.
const (
	mostForms      = 300                    // asked for in one run, over every source
	betweenForms   = 500 * time.Millisecond // at least, between the starts of two requests, whatever their source
	failuresInARow = 3                      // end a source's forms, since each may have taken its whole time limit
)

// sourceForms is what came of one source's forms in a run.
type sourceForms struct {
	read, unknown, failed, left int // left are due and were not asked for, or not stored

	inARow  int   // the failures since the last answer
	stopped bool  // the source is asked for no more
	last    error // why the last form that failed did
}

// forms reads the application forms that are due, of the sources that have a
// reader of them, and reports whether the run itself held up. Forms are an extra
// on boards that have been read already, so nothing a source answers fails the
// run, and only the database can.
//
// Invariant: at most one form is asked for at a time, over every run. Once ctx
// ends, the form in hand is not stored and no further one is asked for.
func (r *Runner) forms(ctx context.Context, sources []Source) bool {
	readers := map[string]Forms{}
	var names []string
	for _, source := range sources {
		if source.Forms != nil {
			readers[source.Name] = source.Forms
			names = append(names, source.Name)
		}
	}
	if len(names) == 0 {
		return true
	}
	lock, due, err := r.dueForms(ctx, names)
	if lock != nil {
		defer r.unlockForms(ctx, lock)
	}
	switch {
	case ctx.Err() != nil:
		r.Log.Warn("forms not read", "outcome", "skipped", "reason", "interrupted")
		return true
	case errors.Is(err, store.ErrLocked):
		r.Log.Info("forms not read", "outcome", "skipped", "reason", "locked")
		return true
	case err != nil:
		r.problem(ctx, "forms not read", err)
		return false
	}

	came := map[string]*sourceForms{}
	for _, name := range names {
		came[name] = &sourceForms{}
	}
	asked := 0
	var next time.Time // when the next form may be asked for
	var storeErr error
	for _, posting := range due {
		of := came[posting.Source]
		if of.stopped || asked == mostForms || storeErr != nil || !waitUntil(ctx, next) {
			of.left++
			continue
		}
		asked++
		next = time.Now().Add(cmp.Or(r.betweenForms, betweenForms))
		storeErr = r.form(ctx, lock, readers[posting.Source], posting, of)
	}
	for _, name := range names {
		r.logForms(ctx, name, came[name])
	}
	if storeErr != nil && ctx.Err() == nil {
		r.problem(ctx, "forms not stored", storeErr)
		return false
	}
	return true
}

// dueForms takes the lock on forms and finds those that are due. It returns the
// lock it took even when what followed failed, for the caller to release.
func (r *Runner) dueForms(ctx context.Context, sources []string) (*store.FormsLock, []store.DueForm, error) {
	lock, err := r.Store.LockForms(ctx)
	if err != nil {
		return nil, nil, err
	}
	due, err := r.Store.DueForms(ctx, lock, sources)
	return lock, due, err
}

// form asks for one posting's form, stores what came of it and counts it. An
// error is the database's, or the end of ctx, and then nothing was stored.
//
// A job its source does not know is an unknown form, like an answer with no form
// in it: asking again would not change either until the board says the job
// changed.
func (r *Runner) form(ctx context.Context, lock *store.FormsLock, reader Forms, due store.DueForm, of *sourceForms) error {
	counts, unread := reader.Form(ctx, due.Board, due.ExternalID)
	if ctx.Err() != nil {
		of.left++
		return ctx.Err()
	}
	answered := 0 // the status of an answer that was not a 200
	if status := (*feed.StatusError)(nil); errors.As(unread, &status) {
		answered = status.Code
	}
	if answered == http.StatusNotFound {
		unread = nil
	}

	var err error
	if unread == nil {
		err = r.Store.StoreForm(ctx, lock, due, counts)
	} else {
		err = r.Store.FormNotRead(ctx, lock, due)
	}
	switch {
	case err != nil:
		of.left++
	case unread != nil:
		of.failed++
		of.inARow++
		of.last = unread
		of.stopped = of.inARow == failuresInARow ||
			answered == http.StatusTooManyRequests || answered == http.StatusForbidden
	case counts == nil:
		of.unknown++
		of.inARow = 0
	default:
		of.read++
		of.inARow = 0
	}
	return err
}

// waitUntil reports false, at once, when ctx ends first.
func waitUntil(ctx context.Context, at time.Time) bool {
	if ctx.Err() != nil {
		return false
	}
	timer := time.NewTimer(time.Until(at))
	defer timer.Stop()
	select {
	case <-ctx.Done():
		return false
	case <-timer.C:
		return true
	}
}

// logForms writes one line for a source, with the last failure if there was one,
// and why forms were left if the run's time ended before they were asked for.
// Like every line of a run it holds no address and no text of the source's.
func (r *Runner) logForms(ctx context.Context, source string, of *sourceForms) {
	attributes := []any{"source", source, "read", of.read, "unknown", of.unknown, "failed", of.failed, "left", of.left}
	level := slog.LevelInfo
	if of.failed > 0 {
		level = slog.LevelWarn
		code := failure(context.WithoutCancel(ctx), of.last) // the source's failure, though the run may have ended since
		attributes = append(attributes, "failure", code)
		attributes = append(attributes, detail(code, of.last)...)
	}
	if of.left > 0 && ctx.Err() != nil {
		level = slog.LevelWarn
		attributes = append(attributes, "reason", "interrupted")
	}
	r.Log.Log(ctx, level, "forms read", attributes...)
}

// unlockForms releases the lock on forms, after an interrupt too. Should it fail,
// the lock ends with the run's connection.
func (r *Runner) unlockForms(ctx context.Context, lock *store.FormsLock) {
	unlockCtx, cancel := context.WithTimeout(context.WithoutCancel(ctx), recordTimeout)
	defer cancel()
	_ = r.Store.UnlockForms(unlockCtx, lock)
}
