package run

import (
	"context"
	"net/http"
	"reflect"
	"strings"
	"testing"
	"time"

	"github.com/philbenson/job-board/fetcher/internal/jobicy"
	"github.com/philbenson/job-board/fetcher/internal/store"
	"github.com/philbenson/job-board/fetcher/internal/testdb"
)

// stored adds an open posting of Jobicy's, last seen two days ago, whose expiry
// is this far from now; no expiry at all when it is "".
func (h *harness) stored(t *testing.T, id, expiry string) {
	t.Helper()
	if _, err := h.conn.Exec(context.Background(), `
		INSERT INTO postings (source, board, external_id, title, url, first_seen_at, last_seen_at, expires_at)
		VALUES ('jobicy', 'jobicy', $1, 'Lock Keeper', 'https://jobicy.com/jobs/' || $1,
		        now() - interval '9 days', now() - interval '2 days', now() + nullif($2, '')::interval)`, id, expiry); err != nil {
		t.Fatal(err)
	}
}

func TestAnExpiredPostingClosesAtTheEndOfARunThatDidNotReadItsBoard(t *testing.T) {
	cases := []struct {
		name      string
		arrange   func(*testing.T, *harness, *site, *Source)
		succeeded bool
		runs      []string
	}{
		{name: "the settings name no place", succeeded: true,
			arrange: func(_ *testing.T, _ *harness, _ *site, source *Source) { source.Boards = nil }},
		{name: "the source refuses a place", runs: []string{"jobicy failed status 0/0/0"},
			arrange: func(_ *testing.T, _ *harness, s *site, _ *Source) {
				s.refuse, s.code = "/api/jobs", http.StatusBadRequest
			}},
		{name: "the last start was within the hour", succeeded: true, runs: []string{"jobicy succeeded - 0/0/0"},
			arrange: func(t *testing.T, h *harness, _ *site, _ *Source) {
				now := time.Now()
				if err := h.runner.Store.RecordRun(context.Background(), store.Run{Source: jobicy.Source, Board: jobicy.Board,
					StartedAt: now, FinishedAt: now, Outcome: store.Succeeded}); err != nil {
					t.Fatal(err)
				}
			}},
		{name: "another run holds the board", runs: []string{"jobicy failed locked 0/0/0"},
			arrange: func(t *testing.T, _ *harness, _ *site, _ *Source) {
				other, err := store.Connect(context.Background(), testdb.URL())
				if err != nil {
					t.Fatal(err)
				}
				t.Cleanup(func() { _ = other.Close(context.Background()) })
				if _, err := other.LockBoard(context.Background(), jobicy.Source, jobicy.Board); err != nil {
					t.Fatal(err)
				}
			}},
		{name: "the links cannot be read",
			arrange: func(t *testing.T, h *harness, _ *site, source *Source) {
				source.Boards = nil
				if _, err := h.conn.Exec(context.Background(), "ALTER TABLE pasted_links RENAME TO pasted_links_away"); err != nil {
					t.Fatal(err)
				}
				t.Cleanup(func() {
					if _, err := h.conn.Exec(context.Background(), "ALTER TABLE pasted_links_away RENAME TO pasted_links"); err != nil {
						t.Error(err)
					}
				})
			}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			h := newHarness(t)
			s := &site{}
			source := h.jobicy(t, s)
			h.stored(t, "1", "-15 days")
			h.stored(t, "2", "15 days")
			h.stored(t, "3", "")
			c.arrange(t, h, s, &source)

			if ok := h.runner.Boards(context.Background(), source); ok != c.succeeded {
				t.Errorf("Boards reported %t, want %t; log:\n%s", ok, c.succeeded, h.log)
			}

			if got, want := h.openJobs(t), []string{"2 2", "3 2"}; !reflect.DeepEqual(got, want) {
				t.Errorf("open jobs and days since each was seen: %q, want %q", got, want)
			}
			if got := h.runs(t); len(got)+len(c.runs) > 0 && !reflect.DeepEqual(got, c.runs) {
				t.Errorf("runs %q, want %q", got, c.runs)
			}
			if want := `level=INFO msg="expired postings closed" closed=1`; !strings.Contains(h.log.String(), want) {
				t.Errorf("log does not say %q:\n%s", want, h.log)
			}
		})
	}
}

func TestAnInterruptedRunStillClosesWhatHasExpired(t *testing.T) {
	h := newHarness(t)
	h.stored(t, "1", "-15 days")
	ctx, interrupt := context.WithCancel(context.Background())
	defer interrupt()
	h.feeds["ottermere"] = func(w http.ResponseWriter, r *http.Request) {
		interrupt()
		<-r.Context().Done()
	}

	if ok := h.runner.Boards(ctx, h.greenhouse("ottermere")); ok {
		t.Error("Boards reported success though it was interrupted")
	}
	if got := h.openJobs(t); len(got) != 0 {
		t.Errorf("open jobs %q, want none; log:\n%s", got, h.log)
	}
}

func TestARunFailsWhenWhatHasExpiredCannotBeClosed(t *testing.T) {
	h := newHarness(t)
	h.stored(t, "1", "-15 days")
	h.useStore(t, withParameter(t, testdb.URL(), "default_transaction_read_only", "on"))

	if ok := h.runner.Boards(context.Background()); ok {
		t.Error("Boards reported success though nothing could be closed")
	}
	if want := `level=ERROR msg="expired postings not closed" failure=database condition=25006`; !strings.Contains(h.log.String(), want) {
		t.Errorf("log does not say %q:\n%s", want, h.log)
	}
}

// Waiting for the row could end in a deadlock, and cost the other run its board.
func TestAnExpiredPostingAnotherRunIsWritingIsLeftToThatRun(t *testing.T) {
	h := newHarness(t)
	h.stored(t, "1", "-15 days")
	h.stored(t, "2", "-15 days")
	h.useStore(t, withParameter(t, testdb.URL(), "lock_timeout", "100"))
	holdRow(t, "1")

	if ok := h.runner.Boards(context.Background()); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}
	if got, want := h.openJobs(t), []string{"1 2"}; !reflect.DeepEqual(got, want) {
		t.Errorf("open jobs %q, want the one held alone, %q", got, want)
	}
}
