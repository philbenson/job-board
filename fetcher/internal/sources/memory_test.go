package sources

import (
	"context"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"runtime"
	"strings"
	"testing"

	"github.com/philbenson/job-board/fetcher/internal/ashby"
	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/greenhouse"
	"github.com/philbenson/job-board/fetcher/internal/jobicy"
	"github.com/philbenson/job-board/fetcher/internal/lever"
	"github.com/philbenson/job-board/fetcher/internal/settings"
)

// An empty job is three bytes as sent and hundreds once read, so a list of them
// read whole would end the function for its memory, and with it the run.
func TestAFeedOfEmptyJobsIsRefusedAtTheFirstOfThem(t *testing.T) {
	const many = 6_400_000 / len("{},")
	empty := "[" + strings.Repeat("{},", many) + "{}]"
	answers := map[string]string{
		greenhouse.Source: `{"jobs":` + empty + `}`,
		ashby.Source:      `{"jobs":` + empty + `}`,
		lever.Source:      empty,
		jobicy.Source:     `{"success":true,"hasMore":false,"jobs":` + empty + `}`,
	}
	var answer string
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		_, _ = io.WriteString(w, answer)
	}))
	t.Cleanup(server.Close)
	clients := Clients{
		Greenhouse: greenhouse.Client{BaseURL: server.URL},
		Lever:      lever.Client{BaseURL: server.URL},
		Ashby:      ashby.Client{BaseURL: server.URL},
		Jobicy:     jobicy.Client{BaseURL: server.URL},
	}
	for _, source := range clients.Configured(settings.Settings{}) {
		t.Run(source.Name, func(t *testing.T) {
			answer = answers[source.Name]
			var before, after runtime.MemStats
			runtime.ReadMemStats(&before)
			_, err := source.Feed.Fetch(context.Background(), "ottermere")
			runtime.ReadMemStats(&after)

			var invalid *feed.InvalidPostingError
			if !errors.As(err, &invalid) || invalid.Position != 1 {
				t.Errorf("the error is %v, want the first job refused", err)
			}
			// The answer itself is 6.4 MB, and more than one copy is made as it comes in.
			if took := (after.TotalAlloc - before.TotalAlloc) / 1_000_000; took >= 100 {
				t.Errorf("reading it allocated %d MB, want less than 100", took)
			}
		})
	}
}
