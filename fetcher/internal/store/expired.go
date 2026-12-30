package store

import "context"

// SKIP LOCKED passes over a row that another run is writing, since waiting for it
// could end in a deadlock. That run closes what has expired at its own end, and
// if it is killed the next run does. NO KEY UPDATE is the lock an UPDATE takes: a
// plain FOR UPDATE would also pass over a posting while a rating of it is being
// stored.
const closeExpired = `
	UPDATE postings SET closed_at = now()
	WHERE id IN (SELECT id FROM postings
	             WHERE closed_at IS NULL AND expires_at <= now()
	             FOR NO KEY UPDATE SKIP LOCKED)`

// CloseExpired closes every open posting whose expiry has passed, on any board,
// and returns how many. It takes no board's lock, so it also closes those of a
// board another run holds.
//
// A posting it closed is not opened again by a RecentOnly feed, unless the feed
// has put the expiry off. An EveryOpen feed that listed an expired posting would
// open it at each run, but none gives an expiry.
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
