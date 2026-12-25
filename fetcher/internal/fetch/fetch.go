// Package fetch is one whole run of the fetcher, from its settings to its last
// application form. The command and the scheduled function both call it, so a run does
// the same whichever starts it.
package fetch

import (
	"context"
	"errors"
	"io"
	"log/slog"

	"github.com/jackc/pgx/v5/pgconn"

	"github.com/philbenson/job-board/fetcher/internal/run"
	"github.com/philbenson/job-board/fetcher/internal/settings"
	"github.com/philbenson/job-board/fetcher/internal/sources"
	"github.com/philbenson/job-board/fetcher/internal/store"
)

// ErrRunFailed: the run started, and one of these went wrong:
//
//   - a board of the settings was not fetched and stored;
//   - the pasted links could not be read;
//   - a board no link names any more was not closed;
//   - a board only a link names was left unread, because the run was interrupted
//     or its source is not one the fetcher knows;
//   - the database failed, or the run was interrupted, on the way;
//   - the run did not hold a lock when it released it.
//
// These are no failure: a linked board that gives no usable answer, the linked
// boards past the most one run reads, a board left alone because its source was
// asked too recently or said it was asked too much, and an application form left
// unread, whatever the source answered and however the run ended. A board of the
// settings that got that answer is itself one that was not fetched.
//
// Any other error means no board was tried.
var ErrRunFailed = errors.New("the run failed: the log says where and why, and fetch_runs does for a board")

// Once reads the settings through getenv, then fetches every configured board
// and every board only a pasted link names, once, with one line per board on
// logs, and then reads the application forms that are due.
//
// Invariant: no error it returns carries the database's address, a server's
// message or a posting's text, so any of them can be printed or reported.
func Once(ctx context.Context, getenv func(string) string, logs io.Writer, clients sources.Clients) error {
	config, err := settings.Load(getenv)
	if err != nil {
		return err
	}
	db, err := store.Connect(ctx, config.DatabaseURL)
	if err != nil {
		return errors.New(connectProblem(err))
	}
	defer db.Close(context.WithoutCancel(ctx))
	if err := db.CheckMigrated(ctx); err != nil {
		if errors.Is(err, store.ErrNotMigrated) {
			return errors.New("the database DATABASE_URL names is not migrated: " +
				"run `uv run alembic upgrade head` in backend/")
		}
		return errors.New("could not check the database DATABASE_URL names is migrated" + condition(err))
	}

	runner := &run.Runner{Store: db, Log: slog.New(slog.NewTextHandler(logs, nil))}
	if !runner.Boards(ctx, clients.Configured(config)...) {
		return ErrRunFailed
	}
	return nil
}

// connectProblem says why the connection failed. The driver's message names
// the server and user, so it is never printed: a server that answered gives
// its PostgreSQL condition code, and one that did not is most likely not
// running.
func connectProblem(err error) string {
	var refused *pgconn.PgError
	if !errors.As(err, &refused) {
		return "could not reach the database DATABASE_URL names; " +
			"for the local one, start it from the repository root with: docker compose up -d --wait db"
	}
	switch refused.Code {
	case "28P01", "28000": // invalid_password, invalid_authorization_specification
		return "the database server refused the user name or password in DATABASE_URL" + condition(err)
	case "3D000": // invalid_catalog_name
		return "the database DATABASE_URL names does not exist" + condition(err)
	default:
		return "the database server refused the connection" + condition(err)
	}
}

// condition is the PostgreSQL condition code an error carries, in words to
// end a message with, or nothing when it carries none.
func condition(err error) string {
	var refused *pgconn.PgError
	if errors.As(err, &refused) {
		return " (PostgreSQL condition " + refused.Code + ")"
	}
	return ""
}
