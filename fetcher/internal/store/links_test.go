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

// attempt records a fetch of a board, this many hours after the moment paste
// counts from.
func (l links) attempt(t *testing.T, source, board string, hour int, outcome Outcome) {
	t.Helper()
	l.attemptAt(t, source, board, time.Date(2026, 10, 1, hour, 0, 0, 0, time.UTC), outcome)
}

func (l links) attemptAt(t *testing.T, source, board string, at time.Time, outcome Outcome) {
	t.Helper()
	run := Run{Source: source, Board: board, StartedAt: at, FinishedAt: at, Outcome: outcome}
	if outcome == Failed {
		run.Failure = "status"
	}
	if err := l.s.RecordRun(context.Background(), run); err != nil {
		t.Fatal(err)
	}
}

// leave records that a person whose links named the board deleted their data,
// this many hours after the moment paste counts from.
func (l links) leave(t *testing.T, source, board string, hour int) {
	t.Helper()
	l.leaveAt(t, source, board, time.Date(2026, 10, 1, hour, 0, 0, 0, time.UTC))
}

// leaveAt keeps of the moment what the backend does, the midnight that ends its day.
func (l links) leaveAt(t *testing.T, source, board string, at time.Time) {
	t.Helper()
	ctx := context.Background()
	kept := time.Date(at.Year(), at.Month(), at.Day()+1, 0, 0, 0, 0, time.UTC)
	if _, err := l.s.conn.Exec(ctx,
		"INSERT INTO left_boards (source, board, left_at) VALUES ($1, $2, $3)", source, board, kept); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if _, err := l.s.conn.Exec(ctx,
			"DELETE FROM left_boards WHERE source = $1 AND board = $2", source, board); err != nil {
			t.Error(err)
		}
	})
}

func TestLinkedBoardsAreTheLiveLinksBoardsOnceEachTheOneTriedLongestAgoFirst(t *testing.T) {
	s := open(t)
	l := newLinks(t, s)
	l.attempt(t, "greenhouse", "larkspur", 1, Succeeded)
	l.attempt(t, "greenhouse", "larkspur", 9, Succeeded)
	l.attempt(t, "greenhouse", "ottermere", 8, Failed)  // an attempt, whatever came of it
	l.attempt(t, "ashby", "quillfeather", 1, Succeeded) // another source's board of that name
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
		{"greenhouse", "quillfeather"}, {"lever", "larkspur"}, // never tried
		{"greenhouse", "ottermere"}, {"greenhouse", "larkspur"},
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

func TestABoardReadMoreThanADayAfterItsLastLinkWentIsNotLeftAndStaysOpen(t *testing.T) {
	s := open(t)
	l := newLinks(t, s)
	boards := []string{"read-within-a-day", "only-failed-since", "read-between-two-links", "other-source-read", "read-since", "empty-since"}
	for _, board := range boards {
		write(t, s, board, sample("1", "Data Engineer"))
		l.paste(t, "greenhouse", board, "1", 10, true)
	}
	l.attempt(t, "greenhouse", "read-within-a-day", 34, Succeeded)
	l.attempt(t, "greenhouse", "only-failed-since", 35, Failed)
	l.paste(t, "greenhouse", "read-between-two-links", "2", 40, true)
	l.attempt(t, "greenhouse", "read-between-two-links", 39, Succeeded)
	l.attempt(t, "lever", "other-source-read", 35, Succeeded)
	l.attempt(t, "greenhouse", "read-since", 35, Succeeded)
	l.attempt(t, "greenhouse", "empty-since", 35, Empty)

	left, err := s.LeftBoards(context.Background())
	if err != nil {
		t.Fatal(err)
	}

	want := []LinkedBoard{
		{"greenhouse", "only-failed-since"}, {"greenhouse", "other-source-read"},
		{"greenhouse", "read-between-two-links"}, {"greenhouse", "read-within-a-day"},
	}
	if !reflect.DeepEqual(left, want) {
		t.Errorf("boards %v, want %v", left, want)
	}
	for _, board := range []string{"read-since", "empty-since"} {
		if closed := closeLeft(t, s, board); closed != 0 {
			t.Errorf("%s: closed %d, want none", board, closed)
		}
	}
}

func TestABoardWhoseLinksWentWithTheirPersonIsLeftAsIfTheyHadBeenRemoved(t *testing.T) {
	s := open(t)
	l := newLinks(t, s) // someone else, who is still there
	for _, board := range []string{
		"theirs-alone", "still-linked", "read-since", "link-went-later", "person-went-later",
		"read-since-both", "never-linked",
	} {
		write(t, s, board, sample("1", "Data Engineer"))
	}
	l.leave(t, "greenhouse", "theirs-alone", 10)
	l.attempt(t, "greenhouse", "theirs-alone", 48, Succeeded) // a day after the midnight that is kept
	l.leave(t, "greenhouse", "still-linked", 10)
	l.paste(t, "greenhouse", "still-linked", "1", 1, false)
	l.leave(t, "greenhouse", "read-since", 10)
	l.attempt(t, "greenhouse", "read-since", 49, Succeeded)
	l.leave(t, "greenhouse", "link-went-later", 10)
	l.paste(t, "greenhouse", "link-went-later", "1", 40, true)
	l.attempt(t, "greenhouse", "link-went-later", 63, Succeeded)
	l.paste(t, "greenhouse", "person-went-later", "1", 10, true)
	l.leave(t, "greenhouse", "person-went-later", 40)
	l.attempt(t, "greenhouse", "person-went-later", 39, Succeeded)
	l.paste(t, "greenhouse", "read-since-both", "1", 10, true)
	l.leave(t, "greenhouse", "read-since-both", 12)
	l.attempt(t, "greenhouse", "read-since-both", 49, Succeeded)
	l.leave(t, "lever", "never-linked", 10) // another source's board of that name

	left, err := s.LeftBoards(context.Background())
	if err != nil {
		t.Fatal(err)
	}

	want := []LinkedBoard{
		{"greenhouse", "link-went-later"}, {"greenhouse", "person-went-later"}, {"greenhouse", "theirs-alone"},
	}
	if !reflect.DeepEqual(left, want) {
		t.Errorf("boards %v, want %v", left, want)
	}
	for board, open := range map[string]int{"theirs-alone": 1, "still-linked": 0, "read-since": 0} {
		if closed := closeLeft(t, s, board); closed != open {
			t.Errorf("%s: closed %d, want %d", board, closed, open)
		}
	}
}

// A run lists the linked boards when it starts and may reach one minutes after
// the person whose link named it has gone, and after midnight.
func TestAReadingUnderWayAsAPersonLeavesLateInTheEveningDoesNotKeepTheirBoardOpen(t *testing.T) {
	s := open(t)
	l := newLinks(t, s)
	write(t, s, "left-late", sample("1", "Data Engineer"))
	left := time.Date(2026, 10, 1, 23, 59, 0, 0, time.UTC)
	l.leaveAt(t, "greenhouse", "left-late", left)
	l.attemptAt(t, "greenhouse", "left-late", left.Add(3*time.Minute), Succeeded)

	if closed := closeLeft(t, s, "left-late"); closed != 1 {
		t.Errorf("closed %d, want 1", closed)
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
