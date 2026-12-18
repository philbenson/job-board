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

// linkedBoards reads the boards live links name and the settings do not, and
// reports whether all of them succeeded. Past mostLinkedBoards the newest named
// are left for a later run, with a warning that says how many.
func (r *Runner) linkedBoards(ctx context.Context, sources []Source, linked []store.LinkedBoard) bool {
	linked = notInSettings(linked, sources)
	if over := len(linked) - mostLinkedBoards; over > 0 {
		r.Log.Warn("boards of links left out", "read", mostLinkedBoards, "left_out", over)
		linked = linked[:mostLinkedBoards]
	}
	allSucceeded := true
	for _, board := range linked {
		at := slices.IndexFunc(sources, func(s Source) bool { return s.Name == board.Source })
		if at < 0 {
			r.Log.Error("board not fetched", "source", board.Source, "board", board.Board,
				"outcome", "skipped", "reason", "unknown source")
			allSucceeded = false
			continue
		}
		if !r.boardOrSkip(ctx, sources[at], board.Board) {
			allSucceeded = false
		}
	}
	return allSucceeded
}

// closeLeftBoards closes the open postings of every board that only removed
// links name: no run reads it again, so nothing else ever would. A board no
// link ever named is never touched, so one dropped from the settings by mistake
// keeps its postings. It reports whether every such board was closed.
func (r *Runner) closeLeftBoards(ctx context.Context, sources []Source) bool {
	left, err := r.Store.LeftBoards(ctx)
	if err != nil {
		r.linksProblem(ctx, "boards links no longer name not read", err)
		return false
	}
	allClosed := true
	for _, board := range notInSettings(left, sources) {
		closed, err := r.closeLeftBoard(ctx, board)
		if err != nil {
			r.linksProblem(ctx, "board no link names any more not closed", err, "source", board.Source, "board", board.Board)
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
	defer func() {
		unlockCtx, cancel := context.WithTimeout(context.WithoutCancel(ctx), recordTimeout)
		defer cancel()
		_ = r.Store.Unlock(unlockCtx, lock) // should it fail, the lock ends with the process
	}()
	return r.Store.CloseLeftBoard(ctx, lock)
}

// linksProblem logs an error from the links' part of a run, which has no row in
// fetch_runs, in the codes and details a board's failure has.
func (r *Runner) linksProblem(ctx context.Context, message string, err error, about ...any) {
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
