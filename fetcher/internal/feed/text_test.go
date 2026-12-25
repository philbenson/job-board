package feed

import (
	"fmt"
	"strings"
	"testing"
	"time"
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

func TestPlacesKeepsWholePlacesUpToItsLimit(t *testing.T) {
	var names []string
	for n := range 1000 {
		names = append(names, fmt.Sprintf("Porto %04d", n)) // ten characters, and two between two places
	}
	kept := strings.Split(Places(names...), "; ")
	if len(kept) != 416 || kept[415] != "Porto 0415" {
		t.Errorf("kept %d places, the last %q, want the 416 that fit in 5,000 characters", len(kept), kept[len(kept)-1])
	}
}

func TestPlacesInOneTextEndsBetweenTwoPlaces(t *testing.T) {
	long := strings.Repeat("Porto, ", 713) + "Lisbon" // 4,997 characters
	cases := []struct{ name, text, want string }{
		{"one place", " Lisbon,\nPortugal\u202e", "Lisbon, Portugal"},
		{"none", " \x00", ""},
		{"as long as it may be", long + " 1a", long + " 1a"},
		{"cut inside a name", long + " 1ab", strings.TrimSuffix(long, ", Lisbon")},
		{"parted by bars", long + " | Braga", long},
		{"nothing to part it by", strings.Repeat("é", 6000), strings.Repeat("é", 5000)},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			if got := PlacesInOneText(c.text); got != c.want {
				t.Errorf("%d characters ending %q, want %d ending %q",
					len([]rune(got)), got[max(0, len(got)-20):], len([]rune(c.want)), c.want[max(0, len(c.want)-20):])
			}
		})
	}
}

func TestLineIsShortAndShowsAsItReads(t *testing.T) {
	long := strings.Repeat("é", maxLine)
	cases := []struct{ name, text, want string }{
		{"already short", "Data Engineer", "Data Engineer"},
		{"space around it and inside it", "\t Data \u00a0\r\n Engineer\u2028", "Data Engineer"},
		{"control characters", "\x00Da\x00ta\x1b \x07 Engi\u009bneer", "Data Engineer"},
		{"a change of direction", "\u202eData\u202c \u2067Engineer\u2069", "Data Engineer"},
		{"another alphabet and an emoji", "مهندس بيانات 🧭", "مهندس بيانات 🧭"},
		{"nothing that shows", " \x00\u202e\n", ""},
		{"as long as it may be", long, long},
		{"too long", long + "é", long},
		{"no space left at the cut", strings.Repeat("é", maxLine-1) + " Engineer", strings.Repeat("é", maxLine-1)},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			if got := Line(c.text); got != c.want {
				t.Errorf("Line(%q) = %q, want %q", c.text, got, c.want)
			}
		})
	}
}

func TestTimeTakesOnlyAMomentTheBackendCanReadBack(t *testing.T) {
	for _, text := range []string{"2026-11-30T09:00:00-05:00", "0001-01-02T00:00:00Z", "9999-12-30T23:59:59Z"} {
		if moment, ok := Time(text); !ok || moment.Format(time.RFC3339) != text {
			t.Errorf("Time(%q) = %v, %t, want that moment", text, moment, ok)
		}
	}
	for _, text := range []string{
		"", "last Tuesday", "2026-11-30 09:00:00", "0001-01-01T00:00:00+01:00", "0001-01-01T23:59:59Z",
		"9999-12-31T00:00:00Z", "9999-12-31T23:59:59-05:00",
	} {
		if moment, ok := Time(text); ok {
			t.Errorf("Time(%q) took it as %v", text, moment)
		}
	}
}

func TestIsWebURLRefusesAnAddressTooLongToKeep(t *testing.T) {
	address := "https://jobs.example.com/"
	address += strings.Repeat("9", 2048-len(address))
	if !IsWebURL(address) {
		t.Error("refused an address of 2,048 characters")
	}
	if IsWebURL(address + "9") {
		t.Error("took an address of 2,049 characters")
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
