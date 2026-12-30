package store

import "context"

// AddSettingsBoards records the boards the settings name on one source, whose
// postings count for everybody. A board the settings no longer name keeps its
// row, since that may be a mistake; RemoveSettingsBoards says when it goes.
func (s *Store) AddSettingsBoards(ctx context.Context, source string, boards []string) error {
	if err := s.reconnect(ctx); err != nil {
		return err
	}
	_, err := s.conn.Exec(ctx, `
		INSERT INTO settings_boards (source, board)
		SELECT $1, unnest($2::text[])
		ON CONFLICT DO NOTHING`, source, boards)
	return err
}

// RemoveSettingsBoards takes out boards that a live link names and the settings
// do not. They are now read for their links alone, so their postings count only
// for the people whose links name them.
func (s *Store) RemoveSettingsBoards(ctx context.Context, linked []LinkedBoard) error {
	sources, boards := make([]string, len(linked)), make([]string, len(linked))
	for at, board := range linked {
		sources[at], boards[at] = board.Source, board.Board
	}
	if err := s.reconnect(ctx); err != nil {
		return err
	}
	_, err := s.conn.Exec(ctx, `
		DELETE FROM settings_boards
		WHERE (source, board) IN (SELECT * FROM unnest($1::text[], $2::text[]))`, sources, boards)
	return err
}
