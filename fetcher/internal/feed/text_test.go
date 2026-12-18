package feed

import (
	"strings"
	"testing"
)

func TestPlacesJoinsEachPlaceOnceInOrder(t *testing.T) {
	cases := map[string][]string{
		"":                         {"", " \x00"},
		"Lisbon":                   {"Lisbon"},
		"Lisbon; Remote, Portugal": {" Lisbon", "Remote, Portugal", "Lisbon", ""},
	}
	for want, names := range cases {
		if got := Places(names...); got != want {
			t.Errorf("Places(%q) = %q, want %q", names, got, want)
		}
	}
}

func TestIsTextIDTakesOnlyWhatIsSafeInALogLine(t *testing.T) {
	for _, id := range []string{"0d1f5e8c-7a2b-4c3d-9e4f-5a6b7c8d9e0f", "77", strings.Repeat("a", 100)} {
		if !IsTextID(id) {
			t.Errorf("IsTextID(%q) refused it", id)
		}
	}
	for _, id := range []string{"", "a b", "a\nlevel=ERROR", "https://jobs.example.com/1", "\x00", strings.Repeat("a", 101)} {
		if IsTextID(id) {
			t.Errorf("IsTextID(%q) took it", id)
		}
	}
}
