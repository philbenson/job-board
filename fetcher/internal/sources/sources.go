// Package sources puts together every source the fetcher reads, so that each
// command that runs it reads the same ones in the same order.
package sources

import (
	"github.com/philbenson/job-board/fetcher/internal/ashby"
	"github.com/philbenson/job-board/fetcher/internal/greenhouse"
	"github.com/philbenson/job-board/fetcher/internal/lever"
	"github.com/philbenson/job-board/fetcher/internal/run"
	"github.com/philbenson/job-board/fetcher/internal/settings"
)

// Clients is one client for each source. Its zero value asks the sources
// themselves.
type Clients struct {
	Greenhouse greenhouse.Client
	Lever      lever.Client
	Ashby      ashby.Client
}

// Configured is every source with the boards config names on it, in the fixed
// order a run reads them. A source with no boards is read not at all.
func (c Clients) Configured(config settings.Settings) []run.Source {
	return []run.Source{
		{Name: greenhouse.Source, Feed: c.Greenhouse, Boards: config.GreenhouseBoards},
		{Name: lever.Source, Feed: c.Lever, Boards: config.LeverBoards},
		{Name: ashby.Source, Feed: c.Ashby, Boards: config.AshbyBoards},
	}
}
