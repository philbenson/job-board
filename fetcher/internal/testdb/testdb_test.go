package testdb

import (
	"context"
	"crypto/rand"
	"errors"
	"fmt"
	"net"
	"os"
	"path/filepath"
	"slices"
	"strings"
	"testing"
	"time"

	"github.com/jackc/pgx/v5"
)

func testServer(t *testing.T) string {
	t.Helper()
	server, err := serverURL(os.Getenv("DATABASE_URL"), filepath.Join(repositoryRoot(), "backend", ".env.example"))
	if err != nil {
		t.Fatal(err)
	}
	return server
}

func adminConnection(t *testing.T, server string) *pgx.Conn {
	t.Helper()
	conn, err := connect(context.Background(), server)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { conn.Close(context.Background()) })
	return conn
}

func existing(t *testing.T, conn *pgx.Conn, names []string) []string {
	t.Helper()
	rows, err := conn.Query(context.Background(), "SELECT datname FROM pg_database WHERE datname = ANY($1) ORDER BY 1", names)
	if err != nil {
		t.Fatal(err)
	}
	found, err := pgx.CollectRows(rows, pgx.RowTo[string])
	if err != nil {
		t.Fatal(err)
	}
	return found
}

func TestCreatesADatabaseNamedAsTheBackendNamesItsOwn(t *testing.T) {
	ctx := context.Background()
	server := testServer(t)
	now := time.Now()
	name, err := create(ctx, server, now)
	if err != nil {
		t.Fatal(err)
	}
	conn := adminConnection(t, server)
	t.Cleanup(func() { _ = drop(ctx, server, name) })

	if created, ok := createdAt(namePrefix, name); !ok || created.Format(timestampLayout) != now.UTC().Format(timestampLayout) {
		t.Errorf("name %q does not carry its UTC creation time", name)
	}
	if !strings.HasPrefix(name, "job_board_test_") || len(name) != len("job_board_test_")+14+1+12 {
		t.Errorf("name %q is not job_board_test_<14 digits>_<12 hex>", name)
	}
	if got := existing(t, conn, []string{name}); len(got) != 1 {
		t.Fatalf("database %s was not created", name)
	}
	if err := drop(ctx, server, name); err != nil {
		t.Fatal(err)
	}
	if got := existing(t, conn, []string{name}); len(got) != 0 {
		t.Errorf("database %s was not dropped", name)
	}
}

// sweptByThisTestAlone is a prefix no suite sweeps, so that one starting at the
// same moment cannot drop what the test plants. It differs from run to run.
func sweptByThisTestAlone() string {
	return "job_board_sweep_" + strings.ToLower(rand.Text()[:8]) + "_"
}

// plant makes databases by name for a test, which drops whatever is left of them.
func plant(t *testing.T, conn *pgx.Conn, names ...string) {
	t.Helper()
	ctx := context.Background()
	t.Cleanup(func() {
		for _, name := range names {
			_, _ = conn.Exec(ctx, "DROP DATABASE IF EXISTS "+pgx.Identifier{name}.Sanitize()+" WITH (FORCE)")
		}
	})
	for _, name := range names {
		if _, err := conn.Exec(ctx, "CREATE DATABASE "+pgx.Identifier{name}.Sanitize()); err != nil {
			t.Fatal(err)
		}
	}
}

// session is a connection to the named database, closed before it is dropped.
func session(t *testing.T, server, name string) *pgx.Conn {
	t.Helper()
	address, err := withDatabase(server, name)
	if err != nil {
		t.Fatal(err)
	}
	return adminConnection(t, address)
}

func TestDropsTestDatabasesOlderThanADayThatNothingIsConnectedTo(t *testing.T) {
	ctx := context.Background()
	server := testServer(t)
	conn := adminConnection(t, server)
	now := time.Now().UTC()
	prefix := sweptByThisTestAlone()
	old := prefix + now.Add(-staleAfter-time.Hour).Format(timestampLayout)
	stale, inUse := old+"_0123456789ab", old+"_0123456789ac"
	recent := prefix + now.Add(-time.Hour).Format(timestampLayout) + "_0123456789ab"
	alike := []string{prefix + "0123456789ab", stale + "_kept"}
	planted := append([]string{stale, inUse, recent}, alike...)
	plant(t, conn, planted...)
	using := session(t, server, inUse)

	if _, err := dropStale(ctx, conn, prefix, now); err != nil {
		t.Fatal(err)
	}
	want := append([]string{inUse, recent}, alike...)
	got := existing(t, conn, planted)
	slices.Sort(want)
	slices.Sort(got)
	if !slices.Equal(got, want) {
		t.Errorf("left %v, want %v", got, want)
	}
	if err := using.Ping(ctx); err != nil {
		t.Errorf("the session on %s was ended: %v", inUse, err)
	}
}

// beforeDrop calls itself just before a connection drops the database it names.
type beforeDrop struct {
	name string
	call func()
}

func (hook beforeDrop) TraceQueryStart(ctx context.Context, _ *pgx.Conn, query pgx.TraceQueryStartData) context.Context {
	if strings.HasPrefix(query.SQL, "DROP DATABASE") && strings.Contains(query.SQL, hook.name) {
		hook.call()
	}
	return ctx
}

func (beforeDrop) TraceQueryEnd(context.Context, *pgx.Conn, pgx.TraceQueryEndData) {}

// PostgreSQL then refuses the drop, after waiting some seconds, and the run goes on.
func TestASessionThatConnectsAsItsOldDatabaseIsDroppedKeepsIt(t *testing.T) {
	ctx := context.Background()
	server := testServer(t)
	now := time.Now().UTC()
	prefix := sweptByThisTestAlone()
	stale := prefix + now.Add(-staleAfter-time.Hour).Format(timestampLayout) + "_0123456789ad"
	plant(t, adminConnection(t, server), stale)

	config, err := pgx.ParseConfig(server)
	if err != nil {
		t.Fatal(err)
	}
	var late *pgx.Conn
	config.Tracer = beforeDrop{stale, func() { late = session(t, server, stale) }}
	conn, err := pgx.ConnectConfig(ctx, config)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { conn.Close(ctx) })

	dropped, err := dropStale(ctx, conn, prefix, now)
	if err != nil {
		t.Fatalf("a drop that was refused failed the run: %v", err)
	}
	if late == nil {
		t.Fatal("the old database was never to be dropped")
	}
	if slices.Contains(dropped, stale) {
		t.Errorf("%s is named among the dropped", stale)
	}
	if err := late.Ping(ctx); err != nil {
		t.Errorf("the session on %s was ended: %v", stale, err)
	}
}

func TestServerURLPrefersTheVariableThenTheExampleFile(t *testing.T) {
	example := filepath.Join(t.TempDir(), ".env.example")
	contents := "# a comment\nDATABASE_URL=postgres://someone:pw@db.example.com:6543/other\n"
	if err := os.WriteFile(example, []byte(contents), 0o600); err != nil {
		t.Fatal(err)
	}
	if got, _ := serverURL("", example); got != "postgres://someone:pw@db.example.com:6543/other" {
		t.Errorf("from the example file: %q", got)
	}
	if got, _ := serverURL("postgresql://a:b@db.example.com/x", example); got != "postgresql://a:b@db.example.com/x" {
		t.Errorf("from the variable: %q", got)
	}
}

func TestAnUnreachableServerIsNamedByTheCommandThatStartsIt(t *testing.T) {
	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	port := listener.Addr().(*net.TCPAddr).Port
	_ = listener.Close() // nothing listens on the port from here on

	_, err = create(context.Background(), fmt.Sprintf("postgresql://job_board:s3cret@127.0.0.1:%d/job_board", port), time.Now())
	if !errors.Is(err, errUnreachable) {
		t.Fatalf("create error = %v, want the unreachable message", err)
	}
	for _, leak := range []string{"s3cret", fmt.Sprint(port), "127.0.0.1"} {
		if strings.Contains(err.Error(), leak) {
			t.Errorf("the message names %q", leak)
		}
	}
	if !strings.Contains(err.Error(), startCommand) {
		t.Errorf("the message %q does not give the start command", err)
	}
}
