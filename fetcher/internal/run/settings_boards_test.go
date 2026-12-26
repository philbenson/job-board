package run

import (
	"context"
	"net/http"
	"reflect"
	"strings"
	"testing"

	"github.com/philbenson/job-board/fetcher/internal/lever"
	"github.com/philbenson/job-board/fetcher/internal/store"
)

// forEverybody is the boards the database says the settings name, by source and name.
func (h *harness) forEverybody(t *testing.T) []string {
	t.Helper()
	return h.strings(t, "SELECT source || ' ' || board FROM settings_boards ORDER BY 1")
}

func TestARunRecordsTheBoardsTheSettingsNameAndNoneThatOnlyLinksName(t *testing.T) {
	h := newHarness(t)
	h.feeds["ottermere"], h.feeds["larkspur"] = answer(fixture), answer(fixture)
	h.paste(t, "larkspur", 9, false)
	h.paste(t, "ottermere", 5, false) // the settings name it too
	// A board that fails is the settings' all the same, and so is another source's of the same name.
	sources := []Source{h.greenhouse("ottermere", "gone"), {Name: lever.Source, Feed: h.client, Lists: store.EveryOpen, Boards: []string{"larkspur"}}}

	want := []string{"greenhouse gone", "greenhouse ottermere", "lever larkspur"}
	for range 2 {
		h.runner.Boards(context.Background(), sources...)
		if got := h.forEverybody(t); !reflect.DeepEqual(got, want) {
			t.Errorf("the settings' boards are %q, want %q", got, want)
		}
	}
}

func TestABoardTheSettingsLoseStaysEverybodysUntilALinkNamesIt(t *testing.T) {
	h := newHarness(t)
	ctx := context.Background()
	h.feeds["ottermere"] = answer(fixture)
	var whileRead []string
	h.feeds["larkspur"] = func(w http.ResponseWriter, r *http.Request) {
		whileRead = h.forEverybody(t)
		answer(fixture)(w, r)
	}
	h.runner.Boards(ctx, h.greenhouse("ottermere", "larkspur"))

	h.runner.Boards(ctx, h.greenhouse("ottermere"))
	if got, want := h.forEverybody(t), []string{"greenhouse larkspur", "greenhouse ottermere"}; !reflect.DeepEqual(got, want) {
		t.Errorf("once dropped, the settings' boards are %q, want %q", got, want)
	}

	h.paste(t, "larkspur", 1, false)
	h.runner.Boards(ctx, h.greenhouse("ottermere"))
	// Already so while the board is read: its new postings must reach nobody else, even for a moment.
	want := []string{"greenhouse ottermere"}
	if !reflect.DeepEqual(whileRead, want) {
		t.Errorf("as the linked board was read, the settings' boards were %q, want %q", whileRead, want)
	}

	h.runner.Boards(ctx, h.greenhouse("ottermere", "larkspur"))
	if got, want := h.forEverybody(t), []string{"greenhouse larkspur", "greenhouse ottermere"}; !reflect.DeepEqual(got, want) {
		t.Errorf("once named again, the settings' boards are %q, want %q", got, want)
	}
}

func TestTheBoardsPastTheLimitOnLinkedOnesAreTakenOutToo(t *testing.T) {
	h := newHarness(t)
	h.feeds["everybody"] = answer(fixture)
	h.runner.Boards(context.Background(), h.greenhouse("zinnia"))
	for n := range mostLinkedBoards {
		h.paste(t, "board-"+string(rune('a'+n%26))+strings.Repeat("x", n/26), 9, false)
	}
	h.paste(t, "zinnia", 9, false) // tried before, so the last of the 201

	h.runner.Boards(context.Background(), h.greenhouse("everybody"))

	if got, want := h.forEverybody(t), []string{"greenhouse everybody"}; !reflect.DeepEqual(got, want) {
		t.Errorf("the settings' boards are %q, want %q", got, want)
	}
}

func TestALinkedBoardThatCannotBeTakenOutOfTheSettingsBoardsIsNotRead(t *testing.T) {
	h := newHarness(t)
	ctx := context.Background()
	h.feeds["ottermere"], h.feeds["larkspur"] = answer(fixture), answer(fixture)
	h.runner.Boards(ctx, h.greenhouse("larkspur"))
	h.paste(t, "larkspur", 9, false)
	h.refuseStatements(t, "DELETE", "settings_boards")

	if ok := h.runner.Boards(ctx, h.greenhouse("ottermere")); ok {
		t.Error("Boards reported success though a linked board stayed everybody's")
	}

	if got, want := h.boardsRead(t), []string{"larkspur", "ottermere"}; !reflect.DeepEqual(got, want) {
		t.Errorf("read %q, want %q", got, want)
	}
	if log := h.log.String(); !strings.Contains(log, "failure=database condition=P0001") {
		t.Errorf("log does not say why:\n%s", log)
	}
}

func TestSettingsBoardsThatCannotBeRecordedFailTheRunAndAreReadAllTheSame(t *testing.T) {
	h := newHarness(t)
	h.feeds["ottermere"] = answer(fixture)
	h.refuseStatements(t, "INSERT", "settings_boards")

	if ok := h.runner.Boards(context.Background(), h.greenhouse("ottermere")); ok {
		t.Error("Boards reported success though the settings' boards were not recorded")
	}

	if got, want := h.runs(t), []string{"ottermere succeeded - 3/3/0"}; !reflect.DeepEqual(got, want) {
		t.Errorf("runs %q, want %q", got, want)
	}
	if log := h.log.String(); !strings.Contains(log, "failure=database condition=P0001") {
		t.Errorf("log does not say why:\n%s", log)
	}
}

// refuseStatements has the database refuse one kind of statement on a table for the test.
func (h *harness) refuseStatements(t *testing.T, statement, table string) {
	t.Helper()
	ctx := context.Background()
	if _, err := h.conn.Exec(ctx, `
		CREATE FUNCTION refuse_statement() RETURNS trigger LANGUAGE plpgsql AS
		$$ BEGIN RAISE EXCEPTION 'refused'; END $$;
		CREATE TRIGGER refuse_statement BEFORE `+statement+` ON `+table+`
		FOR EACH STATEMENT EXECUTE FUNCTION refuse_statement()`); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if _, err := h.conn.Exec(ctx, "DROP FUNCTION refuse_statement CASCADE"); err != nil {
			t.Error(err)
		}
	})
}
