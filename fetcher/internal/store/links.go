package store

import (
	"context"

	"github.com/jackc/pgx/v5"
)

// LinkedBoard is a board that links people pasted name. The links are the
// backend's rows; the fetcher only reads them.
type LinkedBoard struct {
	Source, Board string
}

// LinkedBoards is every board a live link names, once each, the one named
// longest first, so a newly pasted link never moves a board already being read
// past a limit on how many are.
func (s *Store) LinkedBoards(ctx context.Context) ([]LinkedBoard, error) {
	return s.boards(ctx, `
		SELECT source, board FROM pasted_links
		WHERE removed_at IS NULL
		GROUP BY source, board
		ORDER BY min(pasted_at), source, board`)
}

// onlyRemovedLinks holds for a row of a statement over postings when a removed
// link names its board and no live one does. A board no link ever named never
// passes.
const onlyRemovedLinks = `
	EXISTS (SELECT FROM pasted_links AS link
	        WHERE link.source = postings.source AND link.board = postings.board)
	AND NOT EXISTS (SELECT FROM pasted_links AS link
	                WHERE link.source = postings.source AND link.board = postings.board
	                  AND link.removed_at IS NULL)`

// LeftBoards is every board with open postings that removed links name and no
// live one does. The settings may still name some of them, which only the
// caller knows.
func (s *Store) LeftBoards(ctx context.Context) ([]LinkedBoard, error) {
	return s.boards(ctx, `
		SELECT DISTINCT source, board FROM postings
		WHERE closed_at IS NULL AND `+onlyRemovedLinks+`
		ORDER BY source, board`)
}

func (s *Store) boards(ctx context.Context, query string) ([]LinkedBoard, error) {
	if err := s.reconnect(ctx); err != nil {
		return nil, err
	}
	found, err := s.conn.Query(ctx, query)
	if err != nil {
		return nil, err
	}
	return pgx.CollectRows(found, pgx.RowToStructByPos[LinkedBoard])
}

// CloseLeftBoard closes the open postings of the locked board and says how
// many. It asks again that only removed links name the board, so one pasted
// since LeftBoards read them keeps its postings open.
//
// Like WriteBoard it works only through the connection that holds the lock.
func (s *Store) CloseLeftBoard(ctx context.Context, lock *BoardLock) (int, error) {
	if lock.conn != s.conn || lock.conn.IsClosed() {
		return 0, errLockLost
	}
	closed, err := lock.conn.Exec(ctx, `
		UPDATE postings SET closed_at = now()
		WHERE source = $1 AND board = $2 AND closed_at IS NULL AND `+onlyRemovedLinks,
		lock.source, lock.board)
	return int(closed.RowsAffected()), err
}
