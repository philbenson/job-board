package run

import (
	"context"
	"log/slog"
	"slices"

	"github.com/philbenson/job-board/fetcher/internal/store"
)

// mostLinkedBoards is how many boards one run reads for links alone, so the
// links people paste cannot make a run without end.
const mostLinkedBoards = 200

// linkedBoards reads the boards live links name and the settings do not, in the
// order given, and reports whether the run itself held up: a board's own failure
// is recorded and logged as a warning, and one line counts them all. Past
// mostLinkedBoards the rest are left for a later run, which takes them first,
// with a warning that says how many.
//
// First all of them, those left for later too, are taken off the record of the
// settings' boards. While that fails none is read, since its new postings would
// be shown to people who never linked it.
func (r *Runner) linkedBoards(ctx context.Context, sources []Source, linked []store.LinkedBoard) bool {
	linked = notInSettings(linked, sources)
	if len(linked) == 0 {
		return true
	}
	if err := r.Store.RemoveSettingsBoards(ctx, linked); err != nil {
		r.problem(ctx, "boards only links name not read", err)
		return false
	}
	if over := len(linked) - mostLinkedBoards; over > 0 {
		r.Log.Warn("boards of links left out", "read", mostLinkedBoards, "left_out", over)
		linked = linked[:mostLinkedBoards]
	}
	heldUp := true
	count := map[result]int{}
	for _, board := range linked {
		at := slices.IndexFunc(sources, func(s Source) bool { return s.Name == board.Source })
		if at < 0 {
			r.Log.Error("board not fetched", "source", board.Source, "board", board.Board,
				"outcome", "skipped", "reason", "unknown source")
			heldUp = false
			count[skipped]++
			continue
		}
		ended := r.boardOrSkip(ctx, sources[at], board.Board, true)
		count[ended]++
		if ended == runFailed || ended == skipped {
			heldUp = false
		}
	}
	r.Log.Info("boards only links name", "read", count[read],
		"failed", count[boardFailed]+count[runFailed], "skipped", count[skipped]+count[heldBack])
	return heldUp
}

// closeLeftBoards closes the open postings of every board that is read no more
// because its last link went, removed or gone with the data of the person who
// pasted it: no run reads it again, so nothing else ever would. A board the
// settings have lost keeps its postings, since that may be a mistake, but only a
// reading can show that the settings named it: a board that a link now gone
// named is closed unless a reading began more than a day after its last link
// went. It reports whether every left board was closed. Once ctx has ended it
// tries no other, and one line says how many are left for a later run.
func (r *Runner) closeLeftBoards(ctx context.Context, sources []Source) bool {
	left, err := r.Store.LeftBoards(ctx)
	if err != nil {
		r.problem(ctx, "boards links no longer name not read", err)
		return false
	}
	left = notInSettings(left, sources)
	allClosed := true
	for at, board := range left {
		closed, err := r.closeLeftBoard(ctx, board)
		if err != nil && ctx.Err() != nil {
			r.Log.Warn("boards no link names any more not closed", "outcome", "skipped", "reason", "interrupted", "left", len(left)-at)
			return false
		}
		if err != nil {
			r.problem(ctx, "board no link names any more not closed", err, "source", board.Source, "board", board.Board)
			allClosed = false
			continue
		}
		r.Log.Info("board no link names any more closed", "source", board.Source, "board", board.Board, "closed", closed)
	}
	return allClosed
}

// closeLeftBoard closes one board under its lock, as a fetch writes one.
func (r *Runner) closeLeftBoard(ctx context.Context, board store.LinkedBoard) (int, error) {
	lock, err := r.Store.LockBoard(ctx, board.Source, board.Board)
	if err != nil {
		return 0, err
	}
	defer r.unlock(ctx, lock, board.Source, board.Board)
	return r.Store.CloseLeftBoard(ctx, lock)
}

// problem logs an error from a part of a run that has no row in fetch_runs, in
// the codes and details a board's failure has.
func (r *Runner) problem(ctx context.Context, message string, err error, about ...any) {
	code := failure(ctx, err)
	level := slog.LevelError
	if code == FailureLocked { // expected while another run is going, but still a board not closed
		level = slog.LevelWarn
	}
	r.Log.Log(ctx, level, message, slices.Concat(about, []any{"failure", code}, detail(code, err))...)
}

// notInSettings is the boards that no source's own list names, in their order.
func notInSettings(boards []store.LinkedBoard, sources []Source) []store.LinkedBoard {
	return slices.DeleteFunc(slices.Clone(boards), func(board store.LinkedBoard) bool {
		return slices.ContainsFunc(sources, func(s Source) bool {
			return s.Name == board.Source && slices.Contains(s.Boards, board.Board)
		})
	})
}
