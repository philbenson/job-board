package store

import "context"

// A row another transaction is writing is passed over, never waited for: that
// is a run storing its board, which closes what has expired in the same
// transaction, and should it roll back, the next run closes the row. The lock is
// the one an UPDATE takes, so a rating being stored, which only keeps its
// posting from being deleted, does not make the row be passed over.
const closeExpired = `
	UPDATE postings SET closed_at = now()
	WHERE id IN (SELECT id FROM postings
	             WHERE closed_at IS NULL AND expires_at <= now()
	             FOR NO KEY UPDATE SKIP LOCKED)`

// CloseExpired closes every open posting whose expiry has passed, on any board
// of any source, and returns how many. It asks no source and takes no board's
// lock, so it closes those of a board another run holds too.
//
// WriteBoard closes what has expired on a RecentOnly board itself, so it never
// reopens what this closed unless the feed has put the expiry off, and then
// this leaves the posting open. No EveryOpen feed gives an expiry; WriteBoard
// would reopen an expired posting one still listed, until the end of the run.
func (s *Store) CloseExpired(ctx context.Context) (int, error) {
	if err := s.reconnect(ctx); err != nil {
		return 0, err
	}
	closed, err := s.conn.Exec(ctx, closeExpired)
	if err != nil {
		return 0, err
	}
	return int(closed.RowsAffected()), nil
}
