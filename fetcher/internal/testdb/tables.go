package testdb

import (
	"cmp"
	"context"
	"testing"
	"time"

	"github.com/jackc/pgx/v5"
)

// Connect opens a connection to this test binary's database, closed when the
// test ends, after whatever the test itself cleans up.
func Connect(t *testing.T) *pgx.Conn {
	t.Helper()
	ctx := context.Background()
	conn, err := pgx.Connect(ctx, URL())
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = conn.Close(ctx) })
	return conn
}

// EmptyTables empties the postings, all that refers to them, the record of runs
// and the boards the settings name.
func EmptyTables(t *testing.T, conn *pgx.Conn) {
	t.Helper()
	if _, err := conn.Exec(context.Background(), "TRUNCATE postings, fetch_runs, settings_boards CASCADE"); err != nil {
		t.Error(err)
	}
}

// Link is one pasted link. Few tests mind which posting it names or when it
// was pasted, so with no ExternalID it names 1001, and with no Pasted it was
// pasted now.
type Link struct {
	Source, Board, ExternalID string
	Pasted                    time.Time
	Removed                   bool // as soon as it was pasted
}

// Paste adds a link as the backend does. All it adds are one person's, who is taken
// away with them when the test ends.
func Paste(t *testing.T, conn *pgx.Conn, link Link) {
	t.Helper()
	ctx := context.Background()
	if _, err := conn.Exec(ctx,
		"INSERT INTO people (clerk_user_id) VALUES ('user_links') ON CONFLICT DO NOTHING"); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		if _, err := conn.Exec(ctx, "DELETE FROM people WHERE clerk_user_id = 'user_links'"); err != nil {
			t.Error(err)
		}
	})
	pasted := link.Pasted
	if pasted.IsZero() {
		pasted = time.Now()
	}
	if _, err := conn.Exec(ctx, `
		INSERT INTO pasted_links (person_id, source, board, external_id, pasted_at, removed_at)
		SELECT id, $1, $2, $3, $4::timestamptz, CASE WHEN $5 THEN $4::timestamptz END
		FROM people WHERE clerk_user_id = 'user_links'`,
		link.Source, link.Board, cmp.Or(link.ExternalID, "1001"), pasted, link.Removed); err != nil {
		t.Fatal(err)
	}
}
