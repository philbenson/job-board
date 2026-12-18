package store

import (
	"context"
	"errors"
	"reflect"
	"testing"
	"time"
)

// links adds pasted links as the backend does, all one person's, gone with
// them when the test ends.
type links struct {
	s      *Store
	person int64
}

func newLinks(t *testing.T, s *Store) links {
	t.Helper()
	ctx := context.Background()
	l := links{s: s}
	if err := s.conn.QueryRow(ctx,
		"INSERT INTO people (clerk_user_id) VALUES ('user_links') RETURNING id").Scan(&l.person); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if _, err := s.conn.Exec(ctx, "DELETE FROM people WHERE id = $1", l.person); err != nil {
			t.Error(err)
		}
	})
	return l
}

// paste adds one link, pasted this many hours after a fixed moment.
func (l links) paste(t *testing.T, source, board, externalID string, hour int, removed bool) {
	t.Helper()
	pasted := time.Date(2026, 10, 1, hour, 0, 0, 0, time.UTC)
	var removedAt *time.Time
	if removed {
		removedAt = &pasted
	}
	if _, err := l.s.conn.Exec(context.Background(), `
		INSERT INTO pasted_links (person_id, source, board, external_id, pasted_at, removed_at)
		VALUES ($1, $2, $3, $4, $5, $6)`, l.person, source, board, externalID, pasted, removedAt); err != nil {
		t.Fatal(err)
	}
}

func TestLinkedBoardsAreTheLiveLinksBoardsOnceEachOldestFirst(t *testing.T) {
	s := open(t)
	l := newLinks(t, s)
	l.paste(t, "lever", "larkspur", "a", 3, false)
	l.paste(t, "greenhouse", "quillfeather", "1", 2, false)
	l.paste(t, "greenhouse", "ottermere", "1", 2, false)
	l.paste(t, "greenhouse", "larkspur", "2", 4, false)
	l.paste(t, "greenhouse", "larkspur", "1", 1, false)
	l.paste(t, "ashby", "tallow", "b", 0, true)

	boards, err := s.LinkedBoards(context.Background())
	if err != nil {
		t.Fatal(err)
	}

	want := []LinkedBoard{
		{"greenhouse", "larkspur"}, {"greenhouse", "ottermere"}, {"greenhouse", "quillfeather"}, {"lever", "larkspur"},
	}
	if !reflect.DeepEqual(boards, want) {
		t.Errorf("boards %v, want %v", boards, want)
	}
}

func TestLeftBoardsAreThoseOnlyRemovedLinksNameWithPostingsStillOpen(t *testing.T) {
	s := open(t)
	l := newLinks(t, s)
	for _, board := range []string{"left", "still-named", "never-linked"} {
		write(t, s, board, sample("1", "Data Engineer"))
	}
	write(t, s, "already-closed", sample("1", "Data Engineer"))
	write(t, s, "already-closed")
	for _, board := range []string{"left", "still-named", "already-closed", "never-read"} {
		l.paste(t, "greenhouse", board, "1", 0, true)
	}
	l.paste(t, "greenhouse", "left", "2", 1, true)
	l.paste(t, "greenhouse", "still-named", "2", 1, false)
	// Another source's board of the same name says nothing of this one.
	l.paste(t, "lever", "left", "1", 1, false)

	boards, err := s.LeftBoards(context.Background())
	if err != nil {
		t.Fatal(err)
	}

	if want := []LinkedBoard{{"greenhouse", "left"}}; !reflect.DeepEqual(boards, want) {
		t.Errorf("boards %v, want %v", boards, want)
	}
}

func TestCloseLeftBoardClosesItsOpenPostingsAndNoOthers(t *testing.T) {
	s := open(t)
	l := newLinks(t, s)
	write(t, s, "left", sample("1", "Data Engineer"), sample("2", "Designer"))
	write(t, s, "left", sample("1", "Data Engineer"))
	write(t, s, "ottermere", sample("1", "Data Engineer"))
	l.paste(t, "greenhouse", "left", "1", 0, true)
	closedBefore := rows(t, s, "left", 2)[1].ClosedAt

	if closed := closeLeft(t, s, "left"); closed != 1 {
		t.Errorf("closed %d, want 1", closed)
	}

	left := rows(t, s, "left", 2)
	if left[0].ClosedAt == nil || !left[1].ClosedAt.Equal(*closedBefore) {
		t.Errorf("the open posting should close and the closed one keep its time: %+v", left)
	}
	if rows(t, s, "ottermere", 1)[0].ClosedAt != nil {
		t.Error("another board's posting was closed")
	}
}

func TestCloseLeftBoardClosesNothingOnceALiveLinkNamesItOrWhenNoneEverDid(t *testing.T) {
	s := open(t)
	l := newLinks(t, s)
	for _, board := range []string{"pasted-again", "never-linked"} {
		write(t, s, board, sample("1", "Data Engineer"))
	}
	l.paste(t, "greenhouse", "pasted-again", "1", 0, true)
	l.paste(t, "greenhouse", "pasted-again", "1", 1, false)

	for _, board := range []string{"pasted-again", "never-linked"} {
		if closed := closeLeft(t, s, board); closed != 0 || rows(t, s, board, 1)[0].ClosedAt != nil {
			t.Errorf("%s: closed %d, want none", board, closed)
		}
	}
}

func TestCloseLeftBoardRefusesALockWhoseConnectionClosed(t *testing.T) {
	ctx := context.Background()
	s := open(t)
	lock, err := s.LockBoard(ctx, "greenhouse", "left")
	if err != nil {
		t.Fatal(err)
	}
	_ = s.conn.Close(ctx)

	if _, err := s.CloseLeftBoard(ctx, lock); !errors.Is(err, errLockLost) {
		t.Errorf("error %v, want %v", err, errLockLost)
	}
	if _, err := s.LinkedBoards(ctx); err != nil { // reconnects, as the next step of a run would
		t.Errorf("LinkedBoards after the connection closed: %v", err)
	}
}

// closeLeft closes a board as a run does, holding its lock.
func closeLeft(t *testing.T, s *Store, board string) int {
	t.Helper()
	ctx := context.Background()
	lock, err := s.LockBoard(ctx, "greenhouse", board)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = s.Unlock(ctx, lock) }()
	closed, err := s.CloseLeftBoard(ctx, lock)
	if err != nil {
		t.Fatal(err)
	}
	return closed
}
