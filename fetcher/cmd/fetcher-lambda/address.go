package main

import (
	"fmt"
	"net/url"
)

// The database's server first asks after a client that has been silent for
// tcp_keepalives_idle seconds, then asks every tcp_keepalives_interval seconds,
// and ends its session once tcp_keepalives_count questions have had no answer. A
// function stopped at its limit, or an environment AWS freezes or discards, may
// never close its connection, and the default, the operating system's, is two
// hours on Linux: until the session ends it holds the lock on the board it was
// fetching.
const keepalives = "tcp_keepalives_idle=30&tcp_keepalives_interval=10&tcp_keepalives_count=3"

// A proxy in front of the server may answer those probes itself for a function
// that has gone, so the server also ends a session that has asked for nothing
// for 900 seconds, in milliseconds here: as long as a function may run, so a live
// run is never silent for that long. That limit does not count for a session
// inside a transaction, which has one of its own, of 60 seconds. It can be short
// because no transaction here waits for a job board.
const silence = "idle_session_timeout=900000&idle_in_transaction_session_timeout=60000"

// encrypted is the database's address with those settings added, or a refusal
// when the address does not demand encryption: the function reaches the
// database over the internet, and every weaker mode may send the password and
// the data in plain text.
//
// Invariant: a refusal names the parameter the address came from and never
// the address, which carries a password.
func encrypted(address, parameter string) (string, error) {
	parsed, err := url.Parse(address)
	if err != nil { // its message quotes the address
		return "", fmt.Errorf("the parameter %q does not hold a database address", parameter)
	}
	// One value alone, since drivers differ on which of two they follow.
	if modes := parsed.Query()["sslmode"]; len(modes) == 1 {
		switch modes[0] {
		case "require", "verify-ca", "verify-full":
			parsed.RawQuery += "&" + keepalives + "&" + silence
			return parsed.String(), nil
		}
	}
	return "", fmt.Errorf("the database address in the parameter %q must demand encryption: "+
		"end it with sslmode=require, verify-ca or verify-full, once", parameter)
}
