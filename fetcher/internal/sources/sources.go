// Package sources puts together every source the fetcher reads, so that each
// command that runs it reads the same ones in the same order.
package sources

import (
	"github.com/philbenson/job-board/fetcher/internal/ashby"
	"github.com/philbenson/job-board/fetcher/internal/greenhouse"
	"github.com/philbenson/job-board/fetcher/internal/jobicy"
	"github.com/philbenson/job-board/fetcher/internal/lever"
	"github.com/philbenson/job-board/fetcher/internal/run"
	"github.com/philbenson/job-board/fetcher/internal/settings"
	"github.com/philbenson/job-board/fetcher/internal/store"
)

// Clients is one client for each source. One given no address asks nobody, so
// a test that forgets one fails instead of asking the source itself.
type Clients struct {
	Greenhouse greenhouse.Client
	Lever      lever.Client
	Ashby      ashby.Client
	Jobicy     jobicy.Client
}

// Public is the clients that ask the sources themselves, for the programs and
// never for a test.
func Public() Clients {
	return Clients{
		Greenhouse: greenhouse.Client{BaseURL: greenhouse.PublicURL},
		Lever:      lever.Client{BaseURL: lever.PublicURL},
		Ashby:      ashby.Client{BaseURL: ashby.PublicURL},
		Jobicy:     jobicy.Client{BaseURL: jobicy.PublicURL},
	}
}

// Configured is every source with the boards config names on it, in the fixed
// order a run reads them. A source with no boards is still here, since a pasted
// link may name one on any of them but Jobicy. Jobicy has one board, whichever
// places config names, and none when it names no place.
func (c Clients) Configured(config settings.Settings) []run.Source {
	ofPlaces := c.Jobicy
	ofPlaces.Places = config.JobicyPlaces
	var jobicyBoards []string
	if len(config.JobicyPlaces) > 0 {
		jobicyBoards = []string{jobicy.Board}
	}
	return []run.Source{
		{Name: greenhouse.Source, Feed: c.Greenhouse, Lists: store.EveryOpen, Boards: config.GreenhouseBoards,
			// The switch for reading application forms: without this line a run asks for none.
			Forms: c.Greenhouse,
		},
		{Name: lever.Source, Feed: c.Lever, Lists: store.EveryOpen, Boards: config.LeverBoards},
		{Name: ashby.Source, Feed: c.Ashby, Lists: store.EveryOpen, Boards: config.AshbyBoards},
		{Name: jobicy.Source, Feed: ofPlaces, Status: ofPlaces, Lists: store.RecentOnly,
			Every: jobicy.BetweenPasses, Boards: jobicyBoards},
	}
}
