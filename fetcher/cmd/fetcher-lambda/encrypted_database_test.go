package main

import (
	"crypto/tls"
	"io"
	"net"
	"net/http/httptest"
	"net/url"
	"testing"

	"github.com/philbenson/job-board/fetcher/internal/testdb"
)

// encryptedDatabaseURL is the address of the test database through a local
// server that speaks TLS, since the shared test server speaks none. Its
// certificate vouches for nothing, which sslmode=require accepts.
func encryptedDatabaseURL(t *testing.T) string {
	t.Helper()
	address, err := url.Parse(testdb.URL())
	if err != nil {
		t.Fatal("the test database's address does not parse")
	}
	database := address.Host
	if address.Port() == "" {
		database = net.JoinHostPort(address.Hostname(), "5432")
	}

	certified := httptest.NewTLSServer(nil)
	encryption := &tls.Config{Certificates: certified.TLS.Certificates}
	certified.Close() // only its certificate is wanted

	listener, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = listener.Close() })
	go func() {
		for {
			client, err := listener.Accept()
			if err != nil {
				return // closed when the test ends
			}
			go forwardDecrypted(client, encryption, database)
		}
	}()

	address.Host = listener.Addr().String()
	query := address.Query()
	query.Set("sslmode", "require")
	address.RawQuery = query.Encode()
	return address.String()
}

// forwardDecrypted agrees to the client's request for encryption, as
// PostgreSQL would, and passes what it decrypts to the real database.
func forwardDecrypted(client net.Conn, encryption *tls.Config, database string) {
	defer client.Close()
	var request [8]byte // PostgreSQL's SSLRequest: a length and a code, always eight bytes
	if _, err := io.ReadFull(client, request[:]); err != nil {
		return
	}
	if _, err := client.Write([]byte("S")); err != nil {
		return
	}
	server, err := net.Dial("tcp", database)
	if err != nil {
		return
	}
	defer server.Close()
	decrypted := tls.Server(client, encryption)
	go func() {
		_, _ = io.Copy(server, decrypted)
		_ = server.Close()
	}()
	_, _ = io.Copy(decrypted, server)
}
