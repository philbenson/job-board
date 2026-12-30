// Command fetcher-lambda is the fetcher as a scheduled AWS Lambda function. Each
// invocation is one run of what cmd/fetcher runs, with these differences:
//
//   - DATABASE_URL_PARAMETER names the encrypted Systems Manager parameter that
//     holds the database's address;
//   - the connection must be encrypted, and the server ends it when the function
//     falls silent;
//   - the run ends shortly before Lambda would stop it;
//   - a run that cmd/fetcher would not exit 0 from is a failed invocation.
package main

import (
	"context"
	"errors"
	"fmt"
	"io"
	"os"
	"time"

	"github.com/aws/aws-lambda-go/lambda"

	"github.com/philbenson/job-board/fetcher/internal/fetch"
	"github.com/philbenson/job-board/fetcher/internal/sources"
)

// A run ends this long before Lambda stops the function: time to roll back the
// board in hand, record it as interrupted, close the postings that have expired
// and close the connection. The record and the closing each wait up to five
// seconds for a database that does not answer, and the rest is left for the run
// to end with its own error.
const timeToStop = 15 * time.Second

func main() {
	f := &function{
		getenv:        os.Getenv,
		readParameter: fromParameterStore,
		logs:          os.Stderr,
		clients:       sources.Public(),
	}
	lambda.Start(f.handle)
}

// function is one execution environment, which Lambda may keep for many runs, one
// at a time. Its surroundings are passed in for the tests.
type function struct {
	getenv        func(string) string
	readParameter func(ctx context.Context, name string) (string, error)
	logs          io.Writer
	clients       sources.Clients

	address string // the parameter's value once read: kept here alone, never logged or written
}

// handle runs the fetcher once. Each run opens and closes its own database
// connection, since one kept between runs would sit frozen with the environment.
//
// Invariant: no error it returns carries the database's address, since Lambda
// writes the error to the log.
func (f *function) handle(ctx context.Context) error {
	if deadline, ok := ctx.Deadline(); ok {
		var cancel context.CancelFunc
		ctx, cancel = context.WithDeadline(ctx, deadline.Add(-timeToStop))
		defer cancel()
	}
	parameter := f.getenv("DATABASE_URL_PARAMETER")
	if parameter == "" {
		return errors.New("DATABASE_URL_PARAMETER is required: the name of the parameter holding the database's address")
	}
	if f.address == "" {
		address, err := f.readParameter(ctx, parameter)
		if err != nil {
			return err
		}
		f.address = address
	}
	address, err := encrypted(f.address, parameter)
	if err != nil {
		return err
	}
	err = fetch.Once(ctx, func(name string) string {
		if name == "DATABASE_URL" {
			return address
		}
		return f.getenv(name)
	}, f.logs, f.clients)
	if err != nil && !errors.Is(err, fetch.ErrRunFailed) {
		return fmt.Errorf("%w; DATABASE_URL here is the value of the parameter %q", err, parameter)
	}
	return err
}
