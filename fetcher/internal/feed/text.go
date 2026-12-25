package feed

import (
	"net/url"
	"regexp"
	"slices"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"
)

// How much of what a stranger wrote is kept, far past what a real job needs.
// Every title still to be rated is read into memory for each person, so one
// company's must not take it all.
const (
	maxLine    = 500  // characters of a title, a company's name, one place or the pay
	maxPlaces  = 5000 // characters of all the places together
	maxAddress = 2048 // bytes of a job's address
)

// textID is the shape of an id that is text. Both sources that give one give
// a UUID; the shape is wider than that, and still holds an id to what is safe
// in a log line, since a stranger wrote it.
var textID = regexp.MustCompile(`^[A-Za-z0-9_-]{1,100}$`)

// IsTextID reports whether a source's text id has the shape of one.
func IsTextID(id string) bool { return textID.MatchString(id) }

// WithoutNUL removes every NUL character. PostgreSQL refuses it in text, so
// one stray NUL would fail the whole board at every run until the company
// edited the posting; it carries nothing in a title, an address or a
// description, so it is dropped rather than refused.
func WithoutNUL(text string) string {
	return strings.ReplaceAll(text, "\x00", "")
}

// Line is a feed's short text as it is stored: its first 500 characters, on one
// line, with one space between words. The characters that control how text shows
// are dropped, since one in a title would garble whatever is shown around it.
func Line(text string) string {
	var line strings.Builder
	length, space := 0, 0
	for _, character := range text {
		switch {
		case unicode.IsSpace(character):
			space = min(length, 1) // none before the first word
		case unicode.IsControl(character) || changesDirection(character):
		case length+space >= maxLine:
			return line.String()
		default:
			if space == 1 {
				line.WriteByte(' ')
			}
			line.WriteRune(character)
			length, space = length+space+1, 0
		}
	}
	return line.String() // with no space after the last word
}

// changesDirection reports whether a character is an embedding, an override or
// an isolate, which reverse or reorder how the rest of a line shows. The backend
// drops the same ones from what a model writes (DIRECTION_CONTROLS in
// job_board/profile_rules.py).
func changesDirection(character rune) bool {
	return (character >= '\u202a' && character <= '\u202e') || (character >= '\u2066' && character <= '\u2069')
}

// Places is every place a posting names, in the source's order, each once,
// as one line: "Lisbon; Remote, Portugal". A place can hold a comma, so a
// semicolon parts them. Past 5,000 characters the rest of them are left out,
// each kept or left whole.
func Places(names ...string) string {
	var places []string
	length := 0
	for _, name := range names {
		place := Line(name)
		if place == "" || slices.Contains(places, place) {
			continue
		}
		if length += utf8.RuneCountInString(place + "; "); length > maxPlaces+len("; ") {
			break
		}
		places = append(places, place)
	}
	return strings.Join(places, "; ")
}

// Time is a moment as a feed writes it, in the form of RFC 3339, or false for
// any other text and for a moment IsReadable refuses.
func Time(text string) (time.Time, bool) {
	moment, err := time.Parse(time.RFC3339, text)
	return moment, err == nil && IsReadable(moment)
}

// The first and the last whole day of the years 1 to 9999 are left out, because
// a moment on one of them falls outside those years in some time zone.
var (
	firstReadable    = time.Date(1, 1, 2, 0, 0, 0, 0, time.UTC)
	noLongerReadable = time.Date(9999, 12, 31, 0, 0, 0, 0, time.UTC)
)

// IsReadable reports whether the backend can read a moment back. PostgreSQL
// holds years that Python has no date for, and a posting with one of those would
// fail every page and every rating it is part of.
func IsReadable(moment time.Time) bool {
	return !moment.Before(firstReadable) && moment.Before(noLongerReadable)
}

// IsWebURL reports whether raw is an absolute http or https address of at
// most 2,048 bytes. A longer one is refused and not cut, since part of an
// address leads somewhere else.
func IsWebURL(raw string) bool {
	if len(raw) > maxAddress {
		return false
	}
	parsed, err := url.Parse(raw)
	if err != nil {
		return false
	}
	return (parsed.Scheme == "http" || parsed.Scheme == "https") && parsed.Host != ""
}
