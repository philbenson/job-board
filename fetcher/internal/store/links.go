package store

import (
	"context"

	"github.com/jackc/pgx/v5"
)

// LinkedBoard is a board that links people pasted name, or named before they
// went. The links are the backend's rows; the fetcher only reads them.
type LinkedBoard struct {
	Source, Board string
}

// LinkedBoards is every board a live link names, once each: those never tried
// first, then the one last tried longest ago, whatever came of it. A run that
// cannot reach them all leaves the rest at the head of the next one's list, so
// none waits for ever.
func (s *Store) LinkedBoards(ctx context.Context) ([]LinkedBoard, error) {
	return s.boards(ctx, `
		SELECT source, board FROM pasted_links AS link
		WHERE removed_at IS NULL
		GROUP BY source, board
		ORDER BY (SELECT max(started_at) FROM fetch_runs AS attempt
		          WHERE attempt.source = link.source AND attempt.board = link.board) NULLS FIRST,
		         source, board`)
}

// leftByLinks holds for a row named candidate when the board it names is read
// no more because its last link went: a link that is gone named it, no live
// one does, and no reading of it started more than a day after the last went. A
// later reading means the settings named the board too, so the link's going is
// not why it stopped. The day is for a run under way as the link went. A board no
// link ever named never passes.
//
// A link goes in one of two ways. The person removes it, and its row stays and
// says when. Or they delete their data, and all their links' rows go with them:
// left_boards then holds the boards those named and the midnight, in UTC, that
// ends the day the last of them went. The moment itself is not kept, since it
// would tell which boards were one person's. So the day after a link that went
// in this way is between one day and two.
const leftByLinks = `
	(EXISTS (SELECT FROM pasted_links AS link
	         WHERE link.source = candidate.source AND link.board = candidate.board)
	 OR EXISTS (SELECT FROM left_boards AS gone
	            WHERE gone.source = candidate.source AND gone.board = candidate.board))
	AND NOT EXISTS (SELECT FROM pasted_links AS link
	                WHERE link.source = candidate.source AND link.board = candidate.board
	                  AND link.removed_at IS NULL)
	AND NOT EXISTS (SELECT FROM fetch_runs AS reading
	                WHERE reading.source = candidate.source AND reading.board = candidate.board
	                  AND reading.outcome <> 'failed'
	                  AND reading.started_at > greatest(
	                      (SELECT max(link.removed_at) FROM pasted_links AS link
	                       WHERE link.source = candidate.source AND link.board = candidate.board),
	                      (SELECT gone.left_at FROM left_boards AS gone
	                       WHERE gone.source = candidate.source AND gone.board = candidate.board)
	                  ) + interval '1 day')`

// LeftBoards is every board with open postings that is read no more because its
// last link went. The settings may still name some of them, which only
// the caller knows. It starts from the boards that links named, which are few,
// and not from the open postings.
func (s *Store) LeftBoards(ctx context.Context) ([]LinkedBoard, error) {
	return s.boards(ctx, `
		SELECT source, board
		FROM (SELECT source, board FROM pasted_links
		      UNION SELECT source, board FROM left_boards) AS candidate
		WHERE EXISTS (SELECT FROM postings
		              WHERE postings.source = candidate.source AND postings.board = candidate.board
		                AND postings.closed_at IS NULL)
		  AND `+leftByLinks+`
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
// many. It asks again that the board is left, so one a link has named since
// LeftBoards read them keeps its postings open.
//
// Like WriteBoard it works only through the connection that holds the lock.
func (s *Store) CloseLeftBoard(ctx context.Context, lock *BoardLock) (int, error) {
	if lock.conn != s.conn || lock.conn.IsClosed() {
		return 0, errLockLost
	}
	closed, err := lock.conn.Exec(ctx, `
		UPDATE postings AS candidate SET closed_at = now()
		WHERE source = $1 AND board = $2 AND closed_at IS NULL AND `+leftByLinks,
		lock.source, lock.board)
	return int(closed.RowsAffected()), err
}
