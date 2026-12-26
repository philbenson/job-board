package run

import (
	"context"
	"fmt"
	"net/http"
	"reflect"
	"strings"
	"testing"
	"time"

	"github.com/philbenson/job-board/fetcher/internal/greenhouse"
	"github.com/philbenson/job-board/fetcher/internal/store"
	"github.com/philbenson/job-board/fetcher/internal/testdb"
)

// paste adds a link to a posting on a Greenhouse board, pasted minutes ago. A
// removed one was removed as soon as it was pasted.
func (h *harness) paste(t *testing.T, board string, minutesAgo int, removed bool) {
	t.Helper()
	testdb.Paste(t, h.conn, testdb.Link{
		Source: greenhouse.Source, Board: board, Pasted: time.Now().Add(-time.Duration(minutesAgo) * time.Minute), Removed: removed,
	})
}

// boardsRead is the boards this test's runs attempted, in order.
func (h *harness) boardsRead(t *testing.T) []string {
	t.Helper()
	return h.strings(t, "SELECT board FROM fetch_runs ORDER BY id")
}

func (h *harness) openOn(t *testing.T, board string) int {
	t.Helper()
	return len(h.strings(t, "SELECT external_id FROM postings WHERE board = $1 AND closed_at IS NULL", board))
}

func TestBoardsThatOnlyLinksNameAreReadAfterTheSettingsOwn(t *testing.T) {
	h := newHarness(t)
	for _, board := range []string{"ottermere", "quillfeather", "larkspur", "bramblewick"} {
		h.feeds[board] = answer(fixture)
	}
	h.paste(t, "larkspur", 5, false)
	h.paste(t, "bramblewick", 9, false)
	h.paste(t, "quillfeather", 20, false) // the settings name it too

	if ok := h.runner.Boards(context.Background(), h.greenhouse("ottermere", "quillfeather")); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}

	want := []string{"ottermere", "quillfeather", "bramblewick", "larkspur"}
	if got := h.boardsRead(t); !reflect.DeepEqual(got, want) {
		t.Errorf("read %q, want %q", got, want)
	}
	if got := h.openOn(t, "larkspur"); got != 3 {
		t.Errorf("%d open postings on a board a link names, want all 3 of them", got)
	}
}

func TestWithNoLinksOnlyTheSettingsBoardsAreRead(t *testing.T) {
	h := newHarness(t)
	h.feeds["ottermere"] = answer(fixture)

	if ok := h.runner.Boards(context.Background(), h.greenhouse("ottermere")); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}
	if got, want := h.boardsRead(t), []string{"ottermere"}; !reflect.DeepEqual(got, want) {
		t.Errorf("read %q, want %q", got, want)
	}
}

func TestALinkedBoardThatFailsIsRecordedAndCountedAndFailsNeitherTheRunNorTheNextBoard(t *testing.T) {
	h := newHarness(t)
	h.feeds["quillfeather"] = answer(fixture)
	h.paste(t, "larkspur", 9, false) // a 404
	h.paste(t, "quillfeather", 5, false)

	if ok := h.runner.Boards(context.Background(), h.greenhouse()); !ok {
		t.Errorf("a board only a link names failed the run; log:\n%s", h.log)
	}
	want := []string{"larkspur failed status 0/0/0", "quillfeather succeeded - 3/3/0"}
	if got := h.runs(t); !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q", got, want)
	}
	lines := strings.Split(strings.TrimSpace(h.log.String()), "\n")
	if first := lines[0]; !strings.Contains(first, "level=WARN") || !strings.Contains(first, "board=larkspur outcome=failed failure=status") {
		t.Errorf("the failure should be a warning: %s", first)
	}
	if last := lines[len(lines)-1]; !strings.Contains(last, "read=1 failed=1 skipped=0") {
		t.Errorf("the last line does not count the board that failed: %s", last)
	}
}

func TestASettingsBoardThatFailsStillFailsTheRunWhenALinkNamesItToo(t *testing.T) {
	h := newHarness(t)
	h.paste(t, "ottermere", 9, false) // a 404

	if ok := h.runner.Boards(context.Background(), h.greenhouse("ottermere")); ok {
		t.Error("Boards reported success though a board of the settings failed")
	}
	if log := h.log.String(); !strings.Contains(log, "level=ERROR") {
		t.Errorf("the failure should be an error:\n%s", log)
	}
}

func TestTheDatabaseFailingOnALinkedBoardFailsTheRun(t *testing.T) {
	h := newHarness(t)
	ctx := context.Background()
	h.feeds["larkspur"] = answer(fixture)
	h.paste(t, "larkspur", 9, false)
	if _, err := h.conn.Exec(ctx, "ALTER TABLE postings ADD CONSTRAINT no_new_ones CHECK (board <> 'larkspur')"); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if _, err := h.conn.Exec(ctx, "ALTER TABLE postings DROP CONSTRAINT no_new_ones"); err != nil {
			t.Error(err)
		}
	})

	if ok := h.runner.Boards(ctx, h.greenhouse()); ok {
		t.Error("Boards reported success though the database refused a board")
	}
	if got, want := h.runs(t), []string{"larkspur failed database 0/0/0"}; !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q", got, want)
	}
	if log := h.log.String(); !strings.Contains(log, "level=ERROR") {
		t.Errorf("the failure should be an error:\n%s", log)
	}
}

func TestALinkedBoardAnotherRunHoldsIsLeftToThatRun(t *testing.T) {
	h := newHarness(t)
	ctx := context.Background()
	h.paste(t, "larkspur", 9, false)
	other, err := store.Connect(ctx, testdb.URL())
	if err != nil {
		t.Fatal(err)
	}
	defer other.Close(ctx)
	if _, err := other.LockBoard(ctx, greenhouse.Source, "larkspur"); err != nil {
		t.Fatal(err)
	}

	if ok := h.runner.Boards(ctx, h.greenhouse()); !ok {
		t.Errorf("a board only a link names failed the run; log:\n%s", h.log)
	}
	if got, want := h.runs(t), []string{"larkspur failed locked 0/0/0"}; !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q", got, want)
	}
}

func TestARunWhoseTimeEndsAmongTheLinkedBoardsHasClosedTheLeftOnesAndTheNextTakesUpTheRest(t *testing.T) {
	h := newHarness(t)
	for _, board := range []string{"bramblewick", "quillfeather", "larkspur"} {
		h.feeds[board] = answer(fixture)
	}
	h.runner.Boards(context.Background(), h.greenhouse("larkspur"))
	h.paste(t, "larkspur", 99, true)
	h.paste(t, "bramblewick", 50, false)
	h.paste(t, "ottermere", 40, false) // the run's time always ends here
	h.paste(t, "quillfeather", 30, false)

	for run := range 2 {
		ctx, end := context.WithCancel(context.Background())
		h.feeds["ottermere"] = func(w http.ResponseWriter, r *http.Request) {
			end()
			<-r.Context().Done()
		}
		if ok := h.runner.Boards(ctx, h.greenhouse()); ok {
			t.Error("Boards reported success though its time ended")
		}
		if got := h.openOn(t, "larkspur"); got != 0 {
			t.Errorf("run %d left %d postings open on the board no link names any more", run+1, got)
		}
	}

	want := []string{"larkspur", "bramblewick", "ottermere", "quillfeather", "bramblewick", "ottermere"}
	if got := h.boardsRead(t); !reflect.DeepEqual(got, want) {
		t.Errorf("read %q, want %q", got, want)
	}
	if log := h.log.String(); !strings.Contains(log, "read=1 failed=1 skipped=1") {
		t.Errorf("log does not count the board the first run did not reach:\n%s", log)
	}
}

func TestABoardOnlyALinkNamedIsClosedByTheRunAfterTheLinkIsRemoved(t *testing.T) {
	h := newHarness(t)
	ctx := context.Background()
	h.feeds["larkspur"] = answer(fixture)
	h.paste(t, "larkspur", 9, false)
	h.runner.Boards(ctx, h.greenhouse())
	if got := h.openOn(t, "larkspur"); got != 3 {
		t.Fatalf("%d open postings while the link lives, want 3", got)
	}
	if _, err := h.conn.Exec(ctx, "UPDATE pasted_links SET removed_at = now()"); err != nil {
		t.Fatal(err)
	}

	if ok := h.runner.Boards(ctx, h.greenhouse()); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}
	if got := h.openOn(t, "larkspur"); got != 0 {
		t.Errorf("%d open postings, want none", got)
	}
}

func TestABoardReadMinutesAfterItsLastLinkWasRemovedIsStillClosedByTheNextRun(t *testing.T) {
	h := newHarness(t)
	ctx := context.Background()
	h.feeds["larkspur"] = answer(fixture)
	h.paste(t, "larkspur", 5, true)
	h.runner.Boards(ctx, h.greenhouse("larkspur")) // as a run under way at the removal would

	h.runner.Boards(ctx, h.greenhouse())
	if got := h.openOn(t, "larkspur"); got != 0 {
		t.Errorf("%d open postings, want none", got)
	}
}

func TestABoardTheSettingsKeptReadingLongAfterALinkToItWentKeepsItsPostingsWhenTheyLoseIt(t *testing.T) {
	h := newHarness(t)
	ctx := context.Background()
	h.feeds["larkspur"] = answer(fixture)
	h.paste(t, "larkspur", 90*24*60, true)
	h.runner.Boards(ctx, h.greenhouse("larkspur"))

	if ok := h.runner.Boards(ctx, h.greenhouse()); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}
	if got := h.openOn(t, "larkspur"); got != 3 {
		t.Errorf("%d open postings, want all 3: an old link is not why the board is read no more", got)
	}
}

func TestOnceItsLastLinkIsRemovedABoardIsReadNoMoreAndItsPostingsClose(t *testing.T) {
	h := newHarness(t)
	ctx := context.Background()
	for _, board := range []string{"ottermere", "quillfeather", "larkspur", "bramblewick"} {
		h.feeds[board] = answer(fixture)
	}
	// Every board is read once and holds three open postings.
	h.runner.Boards(ctx, h.greenhouse("ottermere", "quillfeather", "larkspur", "bramblewick"))
	h.paste(t, "larkspur", 9, true)     // only a removed link names it now
	h.paste(t, "quillfeather", 9, true) // the settings still name it
	// No link ever named bramblewick, and the settings have lost it.

	if ok := h.runner.Boards(ctx, h.greenhouse("ottermere", "quillfeather")); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}

	for board, want := range map[string]int{"ottermere": 3, "quillfeather": 3, "larkspur": 0, "bramblewick": 3} {
		if got := h.openOn(t, board); got != want {
			t.Errorf("%d open postings on %s, want %d", got, board, want)
		}
	}
	if got := len(h.runs(t)); got != 6 {
		t.Errorf("%d runs, want 6: a board that is only closed is not an attempt to read it", got)
	}
	if log := h.log.String(); !strings.Contains(log, "board=larkspur closed=3") {
		t.Errorf("log does not say what was closed:\n%s", log)
	}
}

func TestALinkRemovedWhileTheSettingsBoardsAreReadCountsInThatRun(t *testing.T) {
	h := newHarness(t)
	h.feeds["larkspur"] = answer(fixture)
	h.paste(t, "larkspur", 5, false)
	h.runner.Boards(context.Background(), h.greenhouse())
	h.feeds["ottermere"] = func(w http.ResponseWriter, r *http.Request) {
		if _, err := h.conn.Exec(context.Background(), "UPDATE pasted_links SET removed_at = now()"); err != nil {
			t.Error(err)
		}
		answer(fixture)(w, r)
	}

	if ok := h.runner.Boards(context.Background(), h.greenhouse("ottermere")); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}

	if got, want := h.boardsRead(t), []string{"larkspur", "ottermere"}; !reflect.DeepEqual(got, want) {
		t.Errorf("read %q, want %q", got, want)
	}
	if got := h.openOn(t, "larkspur"); got != 0 {
		t.Errorf("%d postings are open on a board whose last link was removed, want none", got)
	}
}

func TestARemovedLinkClosesNothingWhileALiveOneNamesItsBoard(t *testing.T) {
	h := newHarness(t)
	ctx := context.Background()
	h.feeds["larkspur"] = answer(fixture)
	h.paste(t, "larkspur", 9, true)
	h.paste(t, "larkspur", 5, false)

	if ok := h.runner.Boards(ctx, h.greenhouse()); !ok {
		t.Errorf("Boards reported a failure; log:\n%s", h.log)
	}
	if got := h.openOn(t, "larkspur"); got != 3 {
		t.Errorf("%d open postings, want 3", got)
	}
}

func TestABoardToCloseThatAnotherRunHoldsIsLeftForALaterRunAndFailsThisOne(t *testing.T) {
	h := newHarness(t)
	ctx := context.Background()
	h.feeds["larkspur"] = answer(fixture)
	h.runner.Boards(ctx, h.greenhouse("larkspur"))
	h.paste(t, "larkspur", 9, true)
	other, err := store.Connect(ctx, testdb.URL())
	if err != nil {
		t.Fatal(err)
	}
	defer other.Close(ctx)
	if _, err := other.LockBoard(ctx, greenhouse.Source, "larkspur"); err != nil {
		t.Fatal(err)
	}

	if ok := h.runner.Boards(ctx, h.greenhouse()); ok {
		t.Error("Boards reported success though a board was left open")
	}
	if got := h.openOn(t, "larkspur"); got != 3 {
		t.Errorf("%d open postings, want 3", got)
	}
	if log := h.log.String(); !strings.Contains(log, "failure=locked") {
		t.Errorf("log does not say the board was locked:\n%s", log)
	}
}

func TestARunReadsAtMost200BoardsForLinksAndTheNextStartsWithThoseItLeftOut(t *testing.T) {
	h := newHarness(t)
	for i := range 202 {
		board := fmt.Sprintf("board-%03d", i)
		h.feeds[board] = answer([]byte(`{"jobs": []}`))
		h.paste(t, board, 1000-i, false)
	}
	h.feeds["ottermere"] = answer(fixture)

	if ok := h.runner.Boards(context.Background(), h.greenhouse("ottermere", "board-000")); !ok {
		t.Errorf("leaving a board out failed the run; log:\n%s", h.log)
	}

	read := h.boardsRead(t)
	if len(read) != 202 || read[len(read)-1] != "board-200" {
		t.Errorf("read %d boards, the last %s; want the settings' two and 200 more, board-200 last", len(read), read[len(read)-1])
	}
	if log := h.log.String(); !strings.Contains(log, "level=WARN") || !strings.Contains(log, "left_out=1") {
		t.Error("log does not warn of the board left out")
	}

	h.runner.Boards(context.Background(), h.greenhouse("ottermere", "board-000"))
	if next := h.boardsRead(t)[len(read):]; !reflect.DeepEqual(next[2:4], []string{"board-201", "board-001"}) {
		t.Errorf("after the settings' two the next run read %q, want the board left out, then the one read longest ago", next[2:4])
	}
}

func TestLinksThatCannotBeReadFailTheRunAfterTheSettingsBoardsAndCloseNothing(t *testing.T) {
	h := newHarness(t)
	ctx := context.Background()
	h.feeds["ottermere"], h.feeds["larkspur"] = answer(fixture), answer(fixture)
	h.runner.Boards(ctx, h.greenhouse("larkspur"))
	h.paste(t, "larkspur", 9, true)
	if _, err := h.conn.Exec(ctx, "ALTER TABLE pasted_links RENAME TO pasted_links_away"); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if _, err := h.conn.Exec(ctx, "ALTER TABLE pasted_links_away RENAME TO pasted_links"); err != nil {
			t.Error(err)
		}
	})

	if ok := h.runner.Boards(ctx, h.greenhouse("ottermere")); ok {
		t.Error("Boards reported success though the links could not be read")
	}
	want := []string{"larkspur succeeded - 3/3/0", "ottermere succeeded - 3/3/0"}
	if got := h.runs(t); !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q", got, want)
	}
	if got := h.openOn(t, "larkspur"); got != 3 {
		t.Errorf("%d open postings, want 3: nothing closes on links that were not read", got)
	}
	if log := h.log.String(); !strings.Contains(log, "failure=database condition=42P01") {
		t.Errorf("log does not say why:\n%s", log)
	}
}

func TestAnInterruptedRunReadsNoLinkedBoardAndClosesNothing(t *testing.T) {
	h := newHarness(t)
	h.feeds["larkspur"], h.feeds["bramblewick"] = answer(fixture), answer(fixture)
	h.runner.Boards(context.Background(), h.greenhouse("larkspur"))
	h.paste(t, "larkspur", 9, true)
	h.paste(t, "bramblewick", 5, false)
	ctx, interrupt := context.WithCancel(context.Background())
	defer interrupt()
	h.feeds["ottermere"] = func(w http.ResponseWriter, r *http.Request) {
		interrupt()
		<-r.Context().Done()
	}

	if ok := h.runner.Boards(ctx, h.greenhouse("ottermere")); ok {
		t.Error("Boards reported success though it was interrupted")
	}
	if got, want := h.boardsRead(t), []string{"larkspur", "ottermere"}; !reflect.DeepEqual(got, want) {
		t.Errorf("read %q, want %q", got, want)
	}
	if got := h.openOn(t, "larkspur"); got != 3 {
		t.Errorf("%d open postings, want 3", got)
	}
}

func TestARunInterruptedAsItClosesTheLeftBoardsSaysOnceHowManyItLeft(t *testing.T) {
	h := newHarness(t)
	ctx, interrupt := context.WithCancel(context.Background())
	defer interrupt()
	h.feeds["larkspur"], h.feeds["quillfeather"] = answer(fixture), answer(fixture)
	h.runner.Boards(ctx, h.greenhouse("larkspur", "quillfeather"))
	h.paste(t, "larkspur", 9, true)
	h.paste(t, "quillfeather", 5, true)
	h.log.Reset()
	// The closing of the first board waits until the run's time has ended.
	if _, err := h.conn.Exec(ctx, `
		CREATE FUNCTION wait_for_the_end() RETURNS trigger LANGUAGE plpgsql AS
		$$ BEGIN PERFORM pg_sleep(60); RETURN NULL; END $$;
		CREATE TRIGGER wait_for_the_end BEFORE UPDATE ON postings
		FOR EACH STATEMENT EXECUTE FUNCTION wait_for_the_end()`); err != nil {
		t.Fatal(err)
	}
	drop := func() {
		if _, err := h.conn.Exec(context.Background(), "DROP FUNCTION IF EXISTS wait_for_the_end CASCADE"); err != nil {
			t.Error(err)
		}
	}
	t.Cleanup(drop)
	watching := testdb.Connect(t)
	go func() {
		defer interrupt()
		for waiting := false; !waiting && ctx.Err() == nil; time.Sleep(5 * time.Millisecond) {
			if err := watching.QueryRow(ctx, `
				SELECT EXISTS (SELECT FROM pg_stat_activity
				               WHERE datname = current_database() AND wait_event = 'PgSleep')`).Scan(&waiting); err != nil {
				t.Error(err)
				return
			}
		}
	}()

	if ok := h.runner.everyBoard(ctx, []Source{h.greenhouse()}); ok {
		t.Error("the run reported success though it was interrupted")
	}

	want := `level=WARN msg="boards no link names any more not closed" outcome=skipped reason=interrupted left=2`
	h.expectLog(t, want)
	if lines := strings.Count(h.log.String(), "not closed"); lines != 1 {
		t.Errorf("%d lines on the boards left, want 1:\n%s", lines, h.log)
	}
	drop()
	for _, board := range []string{"larkspur", "quillfeather"} {
		if got := h.openOn(t, board); got != 3 {
			t.Errorf("%s has %d open postings, want 3", board, got)
		}
	}
}
