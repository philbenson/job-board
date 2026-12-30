package store

import (
	"context"
	"errors"
	"reflect"
	"slices"
	"testing"
	"time"

	"github.com/jackc/pgx/v5"

	"github.com/philbenson/job-board/fetcher/internal/posting"
	"github.com/philbenson/job-board/fetcher/internal/testdb"
)

// jobs is a board of a source whose feed lists only its newest postings.
type jobs struct {
	store *Store
	lock  *BoardLock
}

func recentBoard(t *testing.T) jobs {
	t.Helper()
	s := open(t)
	lock, err := s.LockBoard(context.Background(), "jobicy", "jobicy")
	if err != nil {
		t.Fatal(err)
	}
	return jobs{s, lock}
}

// write stores a feed and the answers about the postings it left out.
func (j jobs) write(t *testing.T, answers map[string]posting.Status, postings ...posting.Posting) Counts {
	t.Helper()
	counts, err := j.store.WriteBoard(context.Background(), j.lock,
		Reading{Lists: RecentOnly, Postings: postings, Answers: answers})
	if err != nil {
		t.Fatalf("WriteBoard: %v", err)
	}
	return counts
}

func (j jobs) exec(t *testing.T, statement string, arguments ...any) {
	t.Helper()
	if _, err := j.store.conn.Exec(context.Background(), statement, arguments...); err != nil {
		t.Fatal(err)
	}
}

// open is the ids of the board's open postings, in order.
func (j jobs) open(t *testing.T) []string {
	t.Helper()
	result, err := j.store.conn.Query(context.Background(),
		"SELECT external_id FROM postings WHERE closed_at IS NULL ORDER BY external_id")
	if err != nil {
		t.Fatal(err)
	}
	ids, err := pgx.CollectRows(result, pgx.RowTo[string])
	if err != nil {
		t.Fatal(err)
	}
	return ids
}

var nothing = map[string]posting.Status{}

func TestAPostingARecentFeedLeavesOutClosesOnlyWhenTheSourceSaysSo(t *testing.T) {
	j := recentBoard(t)
	j.write(t, nothing, sample("1", "Data Engineer"), sample("2", "Product Designer"), sample("3", "Editor"))
	before := rows(t, j.store, "jobicy", 3)

	counts := j.write(t, map[string]posting.Status{"1": posting.Open, "2": posting.Closed, "3": posting.Unknown},
		sample("4", "Ferry Engineer"))

	if got, want := j.open(t), []string{"1", "3", "4"}; !slices.Equal(got, want) {
		t.Errorf("open postings %q, want %q", got, want)
	}
	if want := (Counts{Seen: 2, New: 1, Closed: 1}); counts != want {
		t.Errorf("counts %+v, want %+v: the one the source says is open counts as seen", counts, want)
	}
	after := rows(t, j.store, "jobicy", 4)
	if !after[0].LastSeenAt.After(before[0].LastSeenAt) {
		t.Error("the posting the source says is open kept its old last_seen_at")
	}
	if !after[2].LastSeenAt.Equal(before[2].LastSeenAt) {
		t.Error("the posting the source does not know moved its last_seen_at")
	}
}

func TestAPostingWhoseExpiryHasPassedClosesWithoutAnAnswer(t *testing.T) {
	j := recentBoard(t)
	j.write(t, nothing, sample("1", "Data Engineer"), sample("2", "Product Designer"))
	j.exec(t, "UPDATE postings SET expires_at = now() - interval '1 minute' WHERE external_id = '1'")

	counts := j.write(t, nothing)

	if got, want := j.open(t), []string{"2"}; !slices.Equal(got, want) {
		t.Errorf("open postings %q, want %q", got, want)
	}
	if want := (Counts{Closed: 1}); counts != want {
		t.Errorf("counts %+v, want %+v", counts, want)
	}
}

func TestCloseExpiredKeepsTheDateOfAPostingAlreadyClosed(t *testing.T) {
	j := recentBoard(t)
	j.write(t, nothing, sample("1", "Data Engineer"), sample("2", "Product Designer"))
	j.exec(t, "UPDATE postings SET expires_at = now() - interval '9 days'")
	j.exec(t, "UPDATE postings SET closed_at = now() - interval '8 days' WHERE external_id = '1'")
	before := rows(t, j.store, "jobicy", 2)

	closed, err := j.store.CloseExpired(context.Background())

	if err != nil || closed != 1 {
		t.Errorf("CloseExpired gave %d and %v, want 1", closed, err)
	}
	after := rows(t, j.store, "jobicy", 2)
	if !after[0].ClosedAt.Equal(*before[0].ClosedAt) {
		t.Errorf("the posting closed on %s is now closed on %s", before[0].ClosedAt, after[0].ClosedAt)
	}
	if after[1].ClosedAt == nil || !after[1].LastSeenAt.Equal(before[1].LastSeenAt) {
		t.Errorf("the other is %+v, want it closed and last seen as before", after[1])
	}
}

// An interrupt while the links are read closes the connection. CloseExpired comes
// next, with nothing in between that reconnects.
func TestCloseExpiredReconnects(t *testing.T) {
	j := recentBoard(t)
	j.write(t, nothing, sample("1", "Data Engineer"))
	j.exec(t, "UPDATE postings SET expires_at = now() - interval '1 day'")
	_ = j.store.conn.Close(context.Background())

	if closed, err := j.store.CloseExpired(context.Background()); err != nil || closed != 1 {
		t.Errorf("CloseExpired gave %d and %v, want 1", closed, err)
	}
}

// A rating being stored holds its posting this way until it commits.
func TestCloseExpiredClosesAPostingBeingRated(t *testing.T) {
	j := recentBoard(t)
	j.write(t, nothing, sample("1", "Data Engineer"))
	j.exec(t, "UPDATE postings SET expires_at = now() - interval '1 day'")
	rating, err := pgx.Connect(context.Background(), testdb.URL())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = rating.Close(context.Background()) })
	if _, err := rating.Exec(context.Background(), "BEGIN; SELECT FROM postings FOR KEY SHARE"); err != nil {
		t.Fatal(err)
	}

	if closed, err := j.store.CloseExpired(context.Background()); err != nil || closed != 1 {
		t.Errorf("CloseExpired gave %d and %v, want 1", closed, err)
	}
}

func TestAPostingItsFeedListsPastItsExpiryIsLeftClosedByEveryWrite(t *testing.T) {
	j := recentBoard(t)
	expired := sample("1", "Data Engineer")
	passed := time.Now().Add(-time.Minute)
	expired.ExpiresAt = &passed
	for range 2 {
		j.write(t, nothing, expired)

		if closed, err := j.store.CloseExpired(context.Background()); err != nil || closed != 0 {
			t.Errorf("CloseExpired gave %d and %v after the write, want nothing left to close", closed, err)
		}
	}
}

func TestAPostingTheSourceDoesNotKnowClosesOnceThreeDaysHavePassed(t *testing.T) {
	j := recentBoard(t)
	j.write(t, nothing, sample("1", "Data Engineer"), sample("2", "Product Designer"), sample("3", "Editor"))
	j.exec(t, "UPDATE postings SET last_seen_at = now() - interval '71 hours' WHERE external_id = '1'")
	j.exec(t, "UPDATE postings SET last_seen_at = now() - interval '73 hours' WHERE external_id IN ('2', '3')")
	j.ran(t, "jobicy", "jobicy", 24*time.Hour, Succeeded)

	j.write(t, map[string]posting.Status{"1": posting.Unknown, "2": posting.Unknown, "3": posting.Open})

	if got, want := j.open(t), []string{"1", "3"}; !slices.Equal(got, want) {
		t.Errorf("open postings %q, want %q", got, want)
	}
}

// ran records an attempt on a board that started this long ago.
func (j jobs) ran(t *testing.T, source, board string, ago time.Duration, outcome Outcome) {
	t.Helper()
	at := time.Now().Add(-ago)
	run := Run{Source: source, Board: board, StartedAt: at, FinishedAt: at, Outcome: outcome}
	if err := j.store.RecordRun(context.Background(), run); err != nil {
		t.Fatal(err)
	}
}

func TestOnlyAnEarlierFinishedPassOverTheBoardLetsAnUnknownAnswerClose(t *testing.T) {
	j := recentBoard(t)
	j.write(t, nothing, sample("1", "Data Engineer"))
	j.exec(t, "UPDATE postings SET last_seen_at = now() - interval '96 hours'")
	j.ran(t, "jobicy", "jobicy", 97*time.Hour, Succeeded) // the pass that last saw it
	j.ran(t, "jobicy", "jobicy", 48*time.Hour, Failed)
	j.ran(t, "greenhouse", "jobicy", 48*time.Hour, Succeeded)
	j.ran(t, "jobicy", "another", 48*time.Hour, Succeeded)
	id, err := j.store.StartRun(context.Background(), j.lock, time.Hour)
	if err != nil {
		t.Fatal(err)
	}

	j.write(t, map[string]posting.Status{"1": posting.Unknown})

	if got, want := j.open(t), []string{"1"}; !slices.Equal(got, want) {
		t.Fatalf("one unknown answer closed it: open postings %q, want %q", got, want)
	}
	// A pass that finds nothing open has finished all the same.
	if err := j.store.RecordRun(context.Background(), Run{ID: id, Outcome: Empty}); err != nil {
		t.Fatal(err)
	}
	j.write(t, map[string]posting.Status{"1": posting.Unknown})
	if got := j.open(t); len(got) != 0 {
		t.Errorf("open postings %q after a second unknown answer, want none", got)
	}
}

func TestAnswersTouchOnlyTheirOwnBoard(t *testing.T) {
	j := recentBoard(t)
	write(t, j.store, "ottermere", sample("1", "Data Engineer"))
	j.write(t, nothing, sample("1", "Data Engineer"))

	j.write(t, map[string]posting.Status{"1": posting.Closed})

	if rows(t, j.store, "ottermere", 1)[0].ClosedAt != nil {
		t.Error("an answer about one board's posting closed another's with the same id")
	}
	if rows(t, j.store, "jobicy", 1)[0].ClosedAt == nil {
		t.Error("the posting the source says is closed is still open")
	}
}

func TestWriteBoardRefusesAReadingThatDoesNotSayWhatItLists(t *testing.T) {
	j := recentBoard(t)
	j.write(t, nothing, sample("1", "Data Engineer"))
	refused := map[string]struct {
		reading Reading
		want    error
	}{
		"no kind of listing":         {Reading{Answers: nothing}, errNoListing},
		"a recent feed, never asked": {Reading{Lists: RecentOnly}, errNeverAsked},
	}
	for name, c := range refused {
		if _, err := j.store.WriteBoard(context.Background(), j.lock, c.reading); !errors.Is(err, c.want) {
			t.Errorf("%s: error %v, want %v", name, err, c.want)
		}
		if got := j.open(t); !slices.Equal(got, []string{"1"}) {
			t.Errorf("%s: open postings %q, want the one stored", name, got)
		}
	}
}

func TestOpenUnlistedNamesTheOpenPostingsTheFeedLeftOut(t *testing.T) {
	j := recentBoard(t)
	write(t, j.store, "ottermere", sample("9", "Data Engineer"))
	undated := sample("5", "Translator")
	undated.ExpiresAt = nil
	j.write(t, nothing, sample("1", "Data Engineer"), sample("2", "Editor"), sample("3", "Analyst"), sample("4", "Nurse"), undated)
	j.exec(t, "UPDATE postings SET closed_at = now() WHERE external_id = '2'")
	j.exec(t, "UPDATE postings SET expires_at = now() WHERE external_id = '3'")

	got, err := j.store.OpenUnlisted(context.Background(), j.lock, []posting.Posting{sample("1", "Data Engineer")})

	if want := []string{"4", "5"}; err != nil || !slices.Equal(got, want) {
		t.Errorf("OpenUnlisted gave %q and %v, want %q", got, err, want)
	}

	got, err = j.store.OpenUnlisted(context.Background(), j.lock, nil)
	if want := []string{"1", "4", "5"}; err != nil || !slices.Equal(got, want) {
		t.Errorf("with an empty feed, OpenUnlisted gave %q and %v, want %q", got, err, want)
	}
}

// attempts is every fetch_runs row, oldest first.
func (j jobs) attempts(t *testing.T) []string {
	t.Helper()
	result, err := j.store.conn.Query(context.Background(), `
		SELECT format('%s %s %s %s/%s/%s', source, outcome, coalesce(failure, '-'),
		              postings_seen, postings_new, postings_closed)
		FROM fetch_runs ORDER BY id`)
	if err != nil {
		t.Fatal(err)
	}
	found, err := pgx.CollectRows(result, pgx.RowTo[string])
	if err != nil {
		t.Fatal(err)
	}
	return found
}

func TestStartRunLeavesATraceThatRecordRunFinishes(t *testing.T) {
	j := recentBoard(t)
	ctx := context.Background()

	id, err := j.store.StartRun(ctx, j.lock, time.Hour)

	if err != nil {
		t.Fatal(err)
	}
	// What a process killed at this moment would leave.
	if got, want := j.attempts(t), []string{"jobicy failed interrupted 0/0/0"}; !reflect.DeepEqual(got, want) {
		t.Errorf("after the start, fetch_runs holds %q, want %q", got, want)
	}
	run := Run{ID: id, Source: "jobicy", Board: "jobicy", Outcome: Succeeded, Counts: Counts{Seen: 3, New: 2, Closed: 1}}
	if err := j.store.RecordRun(ctx, run); err != nil {
		t.Fatal(err)
	}
	if got, want := j.attempts(t), []string{"jobicy succeeded - 3/2/1"}; !reflect.DeepEqual(got, want) {
		t.Errorf("once finished, fetch_runs holds %q, want %q", got, want)
	}
}

func TestStartRunKeepsTheGapFromTheLastStartHoweverItEnded(t *testing.T) {
	j := recentBoard(t)
	ctx := context.Background()
	if _, err := j.store.StartRun(ctx, j.lock, time.Hour); err != nil {
		t.Fatal(err)
	}

	// The first start's attempt reads as failed, and still counts.
	if _, err := j.store.StartRun(ctx, j.lock, time.Hour); !errors.Is(err, ErrTooSoon) {
		t.Errorf("a second start at once: error %v, want ErrTooSoon", err)
	}
	j.exec(t, "UPDATE fetch_runs SET started_at = now() - interval '59 minutes'")
	if _, err := j.store.StartRun(ctx, j.lock, time.Hour); !errors.Is(err, ErrTooSoon) {
		t.Errorf("a start 59 minutes on: error %v, want ErrTooSoon", err)
	}
	if got := len(j.attempts(t)); got != 1 {
		t.Errorf("starts that were not made left %d rows, want the first alone", got)
	}
	j.exec(t, "UPDATE fetch_runs SET started_at = now() - interval '60 minutes'")
	if _, err := j.store.StartRun(ctx, j.lock, time.Hour); err != nil {
		t.Errorf("a start an hour on: %v", err)
	}
}

func TestStartRunIsNotHeldBackByABoardThatWasNotAsked(t *testing.T) {
	j := recentBoard(t)
	ctx := context.Background()
	now := time.Now()
	for _, run := range []Run{
		{Source: "jobicy", Board: "jobicy", StartedAt: now, FinishedAt: now, Outcome: Failed, Failure: FailureLocked},
		{Source: "greenhouse", Board: "jobicy", StartedAt: now, FinishedAt: now, Outcome: Succeeded},
		{Source: "jobicy", Board: "another", StartedAt: now, FinishedAt: now, Outcome: Succeeded},
	} {
		if err := j.store.RecordRun(ctx, run); err != nil {
			t.Fatal(err)
		}
	}

	if _, err := j.store.StartRun(ctx, j.lock, time.Hour); err != nil {
		t.Errorf("StartRun: %v", err)
	}
}
