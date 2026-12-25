package main

import (
	"context"
	"strings"
	"testing"

	"github.com/jackc/pgx/v5"
)

func TestRefusesAnAddressThatDoesNotDemandEncryption(t *testing.T) {
	const server = "postgresql://fetcher:s3cret@db.example.com:5432/jobs"
	for _, query := range []string{
		"",
		"?sslmode=",
		"?sslmode=disable",
		"?sslmode=allow",
		"?sslmode=prefer",
		"?sslmode=Require",
		"?sslrootcert=system",
		"?SSLMODE=require",
		"?sslmode=require&sslmode=disable",
		"?sslmode=disable&sslmode=require",
		"#sslmode=require",
	} {
		_, err := encrypted(server+query, "/example/database-url")
		if err == nil {
			t.Errorf("accepted an address ending %q", query)
			continue
		}
		if message := err.Error(); !strings.Contains(message, "/example/database-url") ||
			strings.Contains(message, "s3cret") || strings.Contains(message, "db.example.com") {
			t.Errorf("the refusal %q should name the parameter and never the address", message)
		}
	}
}

func TestRefusesWhatIsNoAddressWithoutQuotingIt(t *testing.T) {
	_, err := encrypted("postgresql://fetcher:s3%cret@db.example.com/jobs?sslmode=require", "/example/database-url")
	if err == nil {
		t.Fatal("accepted an address that does not parse")
	}
	if strings.Contains(err.Error(), "cret") {
		t.Errorf("the refusal %q quotes the address", err)
	}
}

func TestTheAddressSetsTimeoutsThatDropASessionWhoseClientHasGone(t *testing.T) {
	ctx := context.Background()
	for _, mode := range []string{"require", "verify-ca", "verify-full"} {
		if _, err := encrypted("postgresql://a:b@db.example.com/jobs?sslmode="+mode, "name"); err != nil {
			t.Errorf("refused sslmode=%s: %v", mode, err)
		}
	}
	address, err := encrypted(encryptedDatabaseURL(t), "name")
	if err != nil {
		t.Fatal(err)
	}
	conn, err := pgx.Connect(ctx, address)
	if err != nil {
		t.Fatal(err)
	}
	defer conn.Close(ctx)
	var idle, interval, count int
	var silent, silentInside string
	err = conn.QueryRow(ctx, "SELECT current_setting('tcp_keepalives_idle')::int, "+
		"current_setting('tcp_keepalives_interval')::int, current_setting('tcp_keepalives_count')::int, "+
		"current_setting('idle_session_timeout'), current_setting('idle_in_transaction_session_timeout')").
		Scan(&idle, &interval, &count, &silent, &silentInside)
	if err != nil {
		t.Fatal(err)
	}
	// Zero would be the server's default, normally two hours before the first probe.
	if idle == 0 || interval == 0 || count == 0 || idle+interval*count > 60 {
		t.Errorf("idle %d, interval %d, count %d: a dead client is kept too long", idle, interval, count)
	}
	// For a proxy that answers the probes for a client that has gone.
	if silent != "15min" || silentInside != "1min" {
		t.Errorf("a silent session ends after %s and one inside a transaction after %s, want 15min and 1min", silent, silentInside)
	}
}
