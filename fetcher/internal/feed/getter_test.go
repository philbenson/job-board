package feed

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
	"time"
)

// serve starts a stand-in for a source's API and returns its address.
func serve(t *testing.T, handler http.HandlerFunc) string {
	t.Helper()
	server := httptest.NewServer(handler)
	t.Cleanup(server.Close)
	return server.URL
}

func TestGetAsksUnderOurUserAgentAndReturnsTheBody(t *testing.T) {
	var got *http.Request
	address := serve(t, func(w http.ResponseWriter, r *http.Request) {
		got = r
		_, _ = w.Write([]byte(`{"jobs": []}`))
	})

	body, err := Getter{}.Get(context.Background(), address+"/board?mode=json")

	if err != nil || string(body) != `{"jobs": []}` {
		t.Errorf("Get gave %q and error %v", body, err)
	}
	if got.URL.Path != "/board" || got.URL.RawQuery != "mode=json" {
		t.Errorf("requested %s", got.URL)
	}
	if got.UserAgent() != UserAgent || got.Header.Get("Accept") != "application/json" {
		t.Errorf("headers %v", got.Header)
	}
}

func TestGetRefusesAnAnswerOtherThanOK(t *testing.T) {
	address := serve(t, func(w http.ResponseWriter, r *http.Request) {
		http.Error(w, "down for maintenance", http.StatusInternalServerError)
	})
	if _, err := (Getter{}).Get(context.Background(), address); !errors.Is(err, ErrStatus) {
		t.Errorf("Get error = %v, want ErrStatus", err)
	}
}

func TestGetRefusesARedirectAsAStatusAndDoesNotFollowIt(t *testing.T) {
	followed := false
	address := serve(t, func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/larkspur" {
			followed = true
			_, _ = w.Write([]byte(`{"jobs": []}`))
			return
		}
		http.Redirect(w, r, "/larkspur", http.StatusFound)
	})

	body, err := Getter{}.Get(context.Background(), address)

	var status *StatusError
	if !errors.As(err, &status) || status.Code != http.StatusFound || !errors.Is(err, ErrStatus) {
		t.Errorf("Get gave %d bytes and error %v, want ErrStatus with 302", len(body), err)
	}
	if followed {
		t.Error("Get followed the redirect to another board")
	}
}

func TestGetRefusesABodyOverTheCap(t *testing.T) {
	body := `{"jobs": [], "meta": {"total": 0}, "padding": "` + strings.Repeat("x", 200) + `"}`
	cases := map[string]http.HandlerFunc{
		"with its length declared": func(w http.ResponseWriter, r *http.Request) {
			_, _ = w.Write([]byte(body))
		},
		"streamed with no length": func(w http.ResponseWriter, r *http.Request) {
			_, _ = w.Write([]byte(body[:10]))
			w.(http.Flusher).Flush() // sends the headers now, so the length is never declared
			_, _ = w.Write([]byte(body[10:]))
		},
	}
	for name, handler := range cases {
		t.Run(name, func(t *testing.T) {
			address := serve(t, handler)
			if _, err := (Getter{MaxBodyBytes: 100}).Get(context.Background(), address); !errors.Is(err, ErrTooLarge) {
				t.Errorf("Get error = %v, want ErrTooLarge", err)
			}
		})
	}
}

func TestGetAcceptsABodyExactlyAtTheCap(t *testing.T) {
	body := `{"jobs": []}`
	address := serve(t, func(w http.ResponseWriter, r *http.Request) {
		_, _ = w.Write([]byte(body))
	})
	if _, err := (Getter{MaxBodyBytes: int64(len(body))}).Get(context.Background(), address); err != nil {
		t.Errorf("Get: %v", err)
	}
}

func TestGetGivesUpOnAServerThatNeverAnswers(t *testing.T) {
	address := serve(t, func(w http.ResponseWriter, r *http.Request) {
		<-r.Context().Done() // holds the request open until the client hangs up
	})

	started := time.Now()
	_, err := Getter{Timeout: 50 * time.Millisecond}.Get(context.Background(), address)
	if !errors.Is(err, ErrRequest) {
		t.Errorf("Get error = %v, want ErrRequest", err)
	}
	if elapsed := time.Since(started); elapsed > 5*time.Second {
		t.Errorf("Get took %v to give up", elapsed)
	}
}

func TestGetReportsAServerThatIsNotThere(t *testing.T) {
	server := httptest.NewServer(http.NotFoundHandler())
	server.Close()
	if _, err := (Getter{}).Get(context.Background(), server.URL); !errors.Is(err, ErrRequest) {
		t.Errorf("Get error = %v, want ErrRequest", err)
	}
}
