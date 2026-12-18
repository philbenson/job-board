package ashby

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/philbenson/job-board/fetcher/internal/feed"
)

func TestFetchAsksOnceForTheWholeBoard(t *testing.T) {
	var asked []string
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		asked = append(asked, r.URL.String())
		_, _ = w.Write(readFixture(t))
	}))
	defer server.Close()

	postings, err := Client{BaseURL: server.URL}.Fetch(context.Background(), "quillfeather")

	if err != nil || len(postings) != 2 {
		t.Errorf("Fetch gave %d postings and error %v, want 2", len(postings), err)
	}
	if len(asked) != 1 || asked[0] != "/posting-api/job-board/quillfeather?includeCompensation=true" {
		t.Errorf("requested %q", asked)
	}
}

func TestFetchPassesOnWhyThereIsNoFeed(t *testing.T) {
	server := httptest.NewServer(http.NotFoundHandler())
	defer server.Close()
	if _, err := (Client{BaseURL: server.URL}).Fetch(context.Background(), "quillfeather"); !errors.Is(err, feed.ErrStatus) {
		t.Errorf("Fetch error = %v, want ErrStatus", err)
	}
}
