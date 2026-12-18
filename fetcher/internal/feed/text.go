package feed

import (
	"net/url"
	"regexp"
	"slices"
	"strings"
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

// Line is a feed's short text as it is stored: no NUL, and no space around it.
func Line(text string) string {
	return strings.TrimSpace(WithoutNUL(text))
}

// Places is every place a posting names, in the source's order, each once,
// as one line: "Lisbon; Remote, Portugal". A place can hold a comma, so a
// semicolon parts them.
func Places(names ...string) string {
	var places []string
	for _, name := range names {
		if place := Line(name); place != "" && !slices.Contains(places, place) {
			places = append(places, place)
		}
	}
	return strings.Join(places, "; ")
}

// IsWebURL reports whether raw is an absolute http or https address.
func IsWebURL(raw string) bool {
	parsed, err := url.Parse(raw)
	if err != nil {
		return false
	}
	return (parsed.Scheme == "http" || parsed.Scheme == "https") && parsed.Host != ""
}
