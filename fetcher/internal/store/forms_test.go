package store

import (
	"context"
	"errors"
	"slices"
	"testing"

	"github.com/jackc/pgx/v5"

	"github.com/philbenson/job-board/fetcher/internal/form"
	"github.com/philbenson/job-board/fetcher/internal/testdb"
)

// forms is a store holding the lock on forms, over Greenhouse postings the
// tests add by hand.
type forms struct {
	*Store
	lock *FormsLock
}

func newForms(t *testing.T) forms {
	t.Helper()
	s := open(t)
	lock, err := s.LockForms(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	return forms{s, lock}
}

func (f forms) exec(t *testing.T, statement string, arguments ...any) {
	t.Helper()
	if _, err := f.conn.Exec(context.Background(), statement, arguments...); err != nil {
		t.Fatal(err)
	}
}

// posting adds an open posting first seen that many hours ago, changed at noon
// on the first of November.
func (f forms) posting(t *testing.T, source, id string, hours int) {
	t.Helper()
	f.exec(t, `
		INSERT INTO postings (source, board, external_id, title, url, source_updated_at, first_seen_at, last_seen_at)
		VALUES ($1, 'ottermere', $2, 'Otter Counter', 'https://jobs.example.com/1', '2026-11-01T12:00:00Z',
		        now() - make_interval(hours => $3), now())`, source, id, hours)
}

// asked records that a posting's form was asked for that many hours ago and last
// read for the change at readFor, or never when that is empty.
func (f forms) asked(t *testing.T, id string, hours int, readFor string) {
	t.Helper()
	f.exec(t, `
		INSERT INTO posting_forms (posting_id, asked_at, read_for)
		SELECT id, now() - make_interval(hours => $2), nullif($3, '')::timestamptz FROM postings WHERE external_id = $1`,
		id, hours, readFor)
}

// rated gives a posting one person's rating, and takes the person away when the
// test ends.
func (f forms) rated(t *testing.T, id, outcome string) {
	t.Helper()
	f.exec(t, `
		WITH person AS (INSERT INTO people (clerk_user_id) VALUES ('user_rates_' || $1) RETURNING id)
		INSERT INTO scores (person_id, posting_id, outcome, score, reason, model)
		SELECT person.id, postings.id, $2, CASE $2 WHEN 'scored' THEN 1 END, CASE $2 WHEN 'scored' THEN 'It is far.' END, 'invented'
		FROM person, postings WHERE external_id = $1`, id, outcome)
	t.Cleanup(func() { f.exec(t, "DELETE FROM people WHERE clerk_user_id = 'user_rates_' || $1", id) })
}

// due is the external ids of the postings whose forms are due, in order.
func (f forms) due(t *testing.T) []string {
	t.Helper()
	var ids []string
	for _, one := range f.dueForms(t) {
		ids = append(ids, one.ExternalID)
	}
	return ids
}

func (f forms) dueForms(t *testing.T) []DueForm {
	t.Helper()
	due, err := f.DueForms(context.Background(), f.lock, []string{"greenhouse"})
	if err != nil {
		t.Fatal(err)
	}
	return due
}

// stored is each form as "external id, read for, written, long, asked just now".
func (f forms) stored(t *testing.T) []string {
	t.Helper()
	rows, err := f.conn.Query(context.Background(), `
		SELECT concat_ws(' ', external_id, coalesce(to_char(read_for AT TIME ZONE 'UTC', 'MM-DD HH24:MI'), '-'),
		                 coalesce(written_answers::text, '-'), coalesce(long_answers::text, '-'),
		                 asked_at > now() - interval '1 minute')
		FROM posting_forms JOIN postings ON postings.id = posting_id ORDER BY external_id`)
	if err != nil {
		t.Fatal(err)
	}
	read, err := pgx.CollectRows(rows, pgx.RowTo[string])
	if err != nil {
		t.Fatal(err)
	}
	return read
}

func TestAFormIsDueWhenNeverAskedForOrOnceADayWhileTheJobHasChangedSince(t *testing.T) {
	const same, before = "2026-11-01T12:00:00Z", "2026-10-01T12:00:00Z"
	cases := []struct {
		name  string
		setUp func(*testing.T, forms)
		due   bool
	}{
		{"never asked for", func(*testing.T, forms) {}, true},
		{"read for the job as it is", func(t *testing.T, f forms) { f.asked(t, "1", 2000, same) }, false},
		{"read before the job changed, a day ago", func(t *testing.T, f forms) { f.asked(t, "1", 21, before) }, true},
		{"read before the job changed, earlier today", func(t *testing.T, f forms) { f.asked(t, "1", 19, before) }, false},
		{"asked for a day ago and never read", func(t *testing.T, f forms) { f.asked(t, "1", 21, "") }, true},
		{"asked for earlier today and never read", func(t *testing.T, f forms) { f.asked(t, "1", 19, "") }, false},
		{"closed", func(t *testing.T, f forms) { f.exec(t, "UPDATE postings SET closed_at = now()") }, false},
		{"of a source nobody asks", func(t *testing.T, f forms) { f.exec(t, "UPDATE postings SET source = 'lever'") }, false},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			f := newForms(t)
			f.posting(t, "greenhouse", "1", 30)
			c.setUp(t, f)
			if due := f.due(t); slices.Equal(due, []string{"1"}) != c.due {
				t.Errorf("due %q, want it due: %t", due, c.due)
			}
		})
	}
}

func TestFormsGoByWhenTheyWereLastAskedForThenRatedJobsThenTheNewest(t *testing.T) {
	f := newForms(t)
	// Stored in another order than the answer's, so the order of storing cannot
	// pass for it.
	f.posting(t, "greenhouse", "asked-old", 50)
	f.posting(t, "greenhouse", "asked-rated", 60)
	f.posting(t, "greenhouse", "new", 1)
	f.posting(t, "greenhouse", "unreadable-rating", 2)
	f.posting(t, "greenhouse", "old-rated", 90)
	f.posting(t, "greenhouse", "rated", 80)
	f.posting(t, "greenhouse", "old", 70)
	f.posting(t, "greenhouse", "asked-yesterday", 3)
	f.asked(t, "asked-old", 48, "")
	f.asked(t, "asked-rated", 24, "")
	f.asked(t, "asked-yesterday", 30, "")
	for _, id := range []string{"asked-rated", "old-rated", "rated"} {
		f.rated(t, id, "scored")
	}
	f.rated(t, "unreadable-rating", "unreadable")
	// Two first seen at one moment come in the order they were stored.
	f.exec(t, "UPDATE postings SET first_seen_at = (SELECT first_seen_at FROM postings WHERE external_id = 'new') "+
		"WHERE external_id = 'unreadable-rating'")

	want := []string{"rated", "old-rated", "new", "unreadable-rating", "old", "asked-old", "asked-yesterday", "asked-rated"}
	if due := f.due(t); !slices.Equal(due, want) {
		t.Errorf("due in the order %q, want %q", due, want)
	}
}

func TestAReadFormIsStoredOverWhatWasThereAndIsNotDueAgain(t *testing.T) {
	for name, c := range map[string]struct {
		counts *form.Counts
		want   string
	}{
		"a form":          {&form.Counts{Written: 3, Long: 1}, "1 11-01 12:00 3 1 t"},
		"an unknown form": {nil, "1 11-01 12:00 - - t"},
	} {
		t.Run(name, func(t *testing.T) {
			f := newForms(t)
			f.posting(t, "greenhouse", "1", 30)
			for range 2 {
				due := f.dueForms(t)
				if len(due) != 1 {
					t.Fatalf("%d forms due, want 1", len(due))
				}
				if err := f.StoreForm(context.Background(), f.lock, due[0], c.counts); err != nil {
					t.Fatal(err)
				}
				if got := f.stored(t); !slices.Equal(got, []string{c.want}) {
					t.Errorf("stored %q, want %q", got, c.want)
				}
				if again := f.due(t); len(again) != 0 {
					t.Errorf("due again: %q", again)
				}
				// As though another answer had been read for an earlier state of the job.
				f.exec(t, `UPDATE posting_forms SET asked_at = now() - interval '2 days', read_for = '2026-01-01',
				                                    written_answers = 9, long_answers = 9`)
			}
		})
	}
}

// The board may say the job changed between the list being read and the form's
// answer, and then the form stored may be the one from before the change.
func TestAFormIsStoredForTheJobAsItWasWhenTheFormWasDue(t *testing.T) {
	f := newForms(t)
	f.posting(t, "greenhouse", "1", 30)
	due := f.dueForms(t)
	f.exec(t, "UPDATE postings SET source_updated_at = '2026-12-01T12:00:00Z'")

	if err := f.StoreForm(context.Background(), f.lock, due[0], &form.Counts{}); err != nil {
		t.Fatal(err)
	}

	if got, want := f.stored(t), []string{"1 11-01 12:00 0 0 t"}; !slices.Equal(got, want) {
		t.Errorf("stored %q, want %q", got, want)
	}
}

func TestAFormThatCouldNotBeReadKeepsWhatWasKnownOfIt(t *testing.T) {
	f := newForms(t)
	f.posting(t, "greenhouse", "never", 30)
	f.posting(t, "greenhouse", "known", 30)
	f.asked(t, "known", 40, "2026-10-01T12:00:00Z")
	f.exec(t, "UPDATE posting_forms SET written_answers = 2, long_answers = 1")

	for _, due := range f.dueForms(t) {
		if err := f.FormNotRead(context.Background(), f.lock, due); err != nil {
			t.Fatal(err)
		}
	}

	if got, want := f.stored(t), []string{"known 10-01 12:00 2 1 t", "never - - - t"}; !slices.Equal(got, want) {
		t.Errorf("stored %q, want %q", got, want)
	}
}

func TestOneRunAtATimeReadsForms(t *testing.T) {
	ctx := context.Background()
	f := newForms(t)
	other, err := Connect(ctx, testdb.URL())
	if err != nil {
		t.Fatal(err)
	}
	defer other.Close(ctx)

	if _, err := other.LockForms(ctx); !errors.Is(err, ErrLocked) {
		t.Errorf("a second run's LockForms gave error %v, want ErrLocked", err)
	}
	if _, err := other.LockBoard(ctx, "greenhouse", "ottermere"); err != nil {
		t.Errorf("a run reading forms holds back a board: %v", err)
	}
	if err := f.UnlockForms(ctx, f.lock); err != nil {
		t.Fatal(err)
	}
	if _, err := other.LockForms(ctx); err != nil {
		t.Errorf("LockForms after the first run's UnlockForms: %v", err)
	}
}

func TestNothingOfFormsIsReadOrWrittenOnceTheLockIsLost(t *testing.T) {
	ctx := context.Background()
	f := newForms(t)
	f.posting(t, "greenhouse", "1", 30)
	due := f.dueForms(t)
	_ = f.conn.Close(ctx)
	if err := f.reconnect(ctx); err != nil {
		t.Fatal(err)
	}

	_, dueErr := f.DueForms(ctx, f.lock, []string{"greenhouse"})
	for name, err := range map[string]error{
		"DueForms":    dueErr,
		"StoreForm":   f.StoreForm(ctx, f.lock, due[0], nil),
		"FormNotRead": f.FormNotRead(ctx, f.lock, due[0]),
	} {
		if !errors.Is(err, errLockLost) {
			t.Errorf("%s gave error %v, want errLockLost", name, err)
		}
	}
	if err := f.UnlockForms(ctx, f.lock); err != nil {
		t.Errorf("UnlockForms gave %v for a lock that went with its connection", err)
	}
}

func TestLockFormsReconnects(t *testing.T) {
	ctx := context.Background()
	s := open(t)
	_ = s.conn.Close(ctx)
	if _, err := s.LockForms(ctx); err != nil {
		t.Errorf("LockForms gave %v after the connection closed", err)
	}
}
