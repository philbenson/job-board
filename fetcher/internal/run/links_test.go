package run

import (
	"context"
	"fmt"
	"net/http"
	"reflect"
	"strings"
	"testing"

	"github.com/philbenson/job-board/fetcher/internal/greenhouse"
	"github.com/philbenson/job-board/fetcher/internal/store"
	"github.com/philbenson/job-board/fetcher/internal/testdb"
)

// paste adds a link to a posting on a Greenhouse board, pasted minutes ago, and
// says whether it has been removed since.
func (h *harness) paste(t *testing.T, board string, minutesAgo int, removed bool) {
	t.Helper()
	ctx := context.Background()
	if _, err := h.conn.Exec(ctx, `
		INSERT INTO people (clerk_user_id) VALUES ('user_links') ON CONFLICT DO NOTHING`); err != nil {
		t.Fatal(err)
	}
	if _, err := h.conn.Exec(ctx, `
		INSERT INTO pasted_links (person_id, source, board, external_id, pasted_at, removed_at)
		SELECT id, 'greenhouse', $1, '1001', now() - make_interval(mins => $2), CASE WHEN $3 THEN now() END
		FROM people WHERE clerk_user_id = 'user_links'`, board, minutesAgo, removed); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if _, err := h.conn.Exec(ctx, "DELETE FROM people WHERE clerk_user_id = 'user_links'"); err != nil {
			t.Error(err)
		}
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

func TestBoardsThatOnlyLinksNameAreReadAfterTheSettingsOwnTheOldestLinkFirst(t *testing.T) {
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

func TestALinkedBoardThatFailsFailsTheRunAndStopsNoOther(t *testing.T) {
	h := newHarness(t)
	h.feeds["bramblewick"] = answer(fixture)
	h.paste(t, "larkspur", 9, false) // a 404
	h.paste(t, "bramblewick", 5, false)

	if ok := h.runner.Boards(context.Background(), h.greenhouse()); ok {
		t.Error("Boards reported success though a linked board failed")
	}
	want := []string{"larkspur failed status 0/0/0", "bramblewick succeeded - 3/3/0"}
	if got := h.runs(t); !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q", got, want)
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

func TestARunReadsAtMost200BoardsForLinksAndSaysHowManyItLeftOut(t *testing.T) {
	h := newHarness(t)
	for i := range 202 { // board-000 was named longest ago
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
