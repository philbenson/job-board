package greenhouse

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/philbenson/job-board/fetcher/internal/feed"
)

func TestFetchAsksForTheBoardWithContent(t *testing.T) {
	var asked string
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		asked = r.URL.String()
		_, _ = w.Write(readFixture(t))
	}))
	defer server.Close()

	postings, err := Client{BaseURL: server.URL}.Fetch(context.Background(), "ottermere")

	if err != nil || len(postings) != 3 {
		t.Errorf("Fetch gave %d postings and error %v, want 3", len(postings), err)
	}
	if asked != "/v1/boards/ottermere/jobs?content=true" {
		t.Errorf("requested %s", asked)
	}
}

func TestFetchPassesOnWhyThereIsNoFeed(t *testing.T) {
	server := httptest.NewServer(http.NotFoundHandler())
	defer server.Close()
	if _, err := (Client{BaseURL: server.URL}).Fetch(context.Background(), "ottermere"); !errors.Is(err, feed.ErrStatus) {
		t.Errorf("Fetch error = %v, want ErrStatus", err)
	}
}
