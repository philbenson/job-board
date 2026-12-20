package greenhouse

import (
	"bytes"
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"os"
	"testing"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/form"
)

// formFrom is what Form makes of one answer, and the address it asked for.
func formFrom(t *testing.T, body []byte, board, id string) (counts *form.Counts, asked string, err error) {
	t.Helper()
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		asked = r.URL.String()
		_, _ = w.Write(body)
	}))
	defer server.Close()
	counts, err = Client{BaseURL: server.URL}.Form(context.Background(), board, id)
	return counts, asked, err
}

func TestFormCountsTheWrittenAnswersOfTheJobsOwnQuestionsAlone(t *testing.T) {
	body, err := os.ReadFile("testdata/form.json")
	if err != nil {
		t.Fatal(err)
	}

	counts, asked, err := formFrom(t, body, "ottermere", "1001")

	// How many otters, and why: not the location, a consent or a favorite river.
	if want := (form.Counts{Written: 2, Long: 1}); err != nil || counts == nil || *counts != want {
		t.Errorf("Form gave %+v and error %v, want %+v", counts, err, want)
	}
	if asked != "/v1/boards/ottermere/jobs/1001?questions=true" {
		t.Errorf("requested %s", asked)
	}
}

func TestFormKeepsAnOddBoardOrIDInsideItsPartOfTheAddress(t *testing.T) {
	_, asked, _ := formFrom(t, []byte(`{}`), "otter/mere", "1001?x=1")
	if asked != "/v1/boards/otter%2Fmere/jobs/1001%3Fx=1?questions=true" {
		t.Errorf("requested %s", asked)
	}
}

func TestAnAnswerWithNoFormThatCanBeReadIsAnUnknownForm(t *testing.T) {
	cases := map[string]string{
		"not JSON":                          `<html>`,
		"cut short":                         `{"questions": [`,
		"a list":                            `[]`,
		"no questions field":                `{"id": 1001, "title": "Data Engineer"}`,
		"questions that are null":           `{"questions": null}`,
		"no question in the list":           `{"questions": []}`,
		"questions of another shape":        `{"questions": {"label": "Why otters?"}}`,
		"a field of a kind not documented":  `{"questions": [{"required": true, "label": "Draw an otter", "fields": [{"name": "q", "type": "input_drawing"}]}]}`,
		"a field with no kind":              `{"questions": [{"required": true, "label": "Why otters?", "fields": [{"name": "q"}]}]}`,
		"a question not saying if required": `{"questions": [{"label": "Why otters?", "fields": [{"name": "q", "type": "textarea"}]}]}`,
	}
	for name, body := range cases {
		t.Run(name, func(t *testing.T) {
			if counts, _, err := formFrom(t, []byte(body), "ottermere", "1001"); counts != nil || err != nil {
				t.Errorf("Form gave %+v and error %v, want an unknown form and no error", counts, err)
			}
		})
	}
}

func TestFormPassesOnWhyThereIsNoAnswer(t *testing.T) {
	server := httptest.NewServer(http.NotFoundHandler())
	defer server.Close()
	var status *feed.StatusError
	_, err := Client{BaseURL: server.URL}.Form(context.Background(), "ottermere", "1001")
	if !errors.As(err, &status) || status.Code != http.StatusNotFound {
		t.Errorf("Form error = %v, want the status 404", err)
	}
}

func TestFormRefusesAnAnswerOverAMegabyteThatABoardCouldHave(t *testing.T) {
	_, _, err := formFrom(t, bytes.Repeat([]byte(" "), 1<<20+1), "ottermere", "1001")
	if !errors.Is(err, feed.ErrTooLarge) {
		t.Errorf("Form error = %v, want ErrTooLarge", err)
	}
}
