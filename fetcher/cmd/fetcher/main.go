// Command fetcher makes one run and exits: it reads the Greenhouse, Lever and
// Ashby boards that its settings or pasted links name, and Jobicy's feed, into
// PostgreSQL, then the application forms that are due from a source that
// publishes them.
//
// It exits 0 when every board its settings name was fetched and stored, or left
// alone because its source was asked too recently, 1 when any of those failed
// or the run itself did, and 2 when its settings are refused, the database
// cannot be reached, or it is not migrated, before any board is tried. A board
// only a pasted link names may fail without changing that, and so may a form.
package main

import (
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"os/signal"
	"syscall"

	"github.com/philbenson/job-board/fetcher/internal/fetch"
	"github.com/philbenson/job-board/fetcher/internal/sources"
)

const (
	exitSucceeded   = 0
	exitBoardFailed = 1
	exitCannotStart = 2
)

func main() {
	// An interrupt cancels the context, so the board in hand rolls back.
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	code := execute(ctx, os.Getenv, os.Stderr, sources.Clients{})
	stop()
	os.Exit(code)
}

// execute runs the fetcher once and gives the exit code, with its surroundings
// passed in so tests can give it their own environment, standard error and feeds.
func execute(ctx context.Context, getenv func(string) string, stderr io.Writer, clients sources.Clients) int {
	err := fetch.Once(ctx, getenv, stderr, clients)
	switch {
	case err == nil:
		return exitSucceeded
	case errors.Is(err, fetch.ErrBoardFailed): // each board's own line is already in the log
		return exitBoardFailed
	default:
		fmt.Fprintln(stderr, err)
		return exitCannotStart
	}
}
