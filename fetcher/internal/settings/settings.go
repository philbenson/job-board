// Package settings reads the fetcher's settings from the environment and
// refuses bad ones before any work starts.
package settings

import (
	"errors"
	"fmt"
	"regexp"
	"slices"
	"strings"

	"github.com/jackc/pgx/v5"
)

const databaseURLForm = "postgresql://user:password@host:port/database"

// infra/app/variables.tf repeats both patterns, to refuse a name before it is
// deployed, and BOARD in the backend's links/addresses.py repeats the first. A
// test of each compares it with these.
var (
	// boardName keeps a board a single path segment of its feed's URL. No name
	// begins with a dot, so none is "." or "..", which a URL reads as a folder.
	boardName = regexp.MustCompile(`^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$`)
	// placeName keeps a place a single entry of Jobicy's filter. None of
	// Jobicy's names for a place has a capital or a dot (read in December 2026).
	placeName = regexp.MustCompile(`^[a-z0-9][a-z0-9_-]{0,99}$`)
)

// entry is what one setting lists: what a refusal calls it, the shape of its
// name, and how the name is written wherever the fetcher uses it.
type entry struct {
	kind    string
	shape   *regexp.Regexp
	written func(name string) string
}

// Greenhouse and Ashby answer a board's name in any letter case, so two
// spellings are one board, written small. Lever answers a name in its own case
// alone (read in December 2026). The backend writes the board of a pasted link
// in the same way, so that a board named here and in a link is one.
var (
	boardInAnyCase = entry{"board", boardName, strings.ToLower}
	boardAsTyped   = entry{"board", boardName, asTyped}
	place          = entry{"place", placeName, asTyped}
)

func asTyped(name string) string { return name }

// Settings is what one run of the fetcher needs.
type Settings struct {
	DatabaseURL string // the plain postgresql:// or postgres:// form; carries a password, so never printed
	// What to read from each source, in the order given, each board's name as
	// the feed is asked for it and the tables hold it. At least one list is not
	// empty.
	GreenhouseBoards []string
	LeverBoards      []string
	AshbyBoards      []string
	JobicyPlaces     []string // the places to read jobs for, since Jobicy has no boards
}

// Load reads DATABASE_URL and each source's list of what to read through getenv.
// A source may be left out, but not every one. Each refusal names its setting
// and what it must be, and every bad setting is reported at once; a refusal
// never quotes the database URL.
func Load(getenv func(string) string) (Settings, error) {
	var config Settings
	var databaseErr, greenhouseErr, leverErr, ashbyErr, jobicyErr, noneErr error
	config.DatabaseURL, databaseErr = loadDatabaseURL(getenv("DATABASE_URL"))
	config.GreenhouseBoards, greenhouseErr = loadList("GREENHOUSE_BOARDS", boardInAnyCase, getenv)
	config.LeverBoards, leverErr = loadList("LEVER_BOARDS", boardAsTyped, getenv)
	config.AshbyBoards, ashbyErr = loadList("ASHBY_BOARDS", boardInAnyCase, getenv)
	config.JobicyPlaces, jobicyErr = loadList("JOBICY_GEO", place, getenv)
	if strings.TrimSpace(getenv("GREENHOUSE_BOARDS")+getenv("LEVER_BOARDS")+getenv("ASHBY_BOARDS")+getenv("JOBICY_GEO")) == "" {
		noneErr = fmt.Errorf("at least one of GREENHOUSE_BOARDS, LEVER_BOARDS, ASHBY_BOARDS and JOBICY_GEO is required: "+
			"a comma-separated list of boards, each matching %s, or of Jobicy's places, each matching %s", boardName, placeName)
	}
	if err := errors.Join(databaseErr, greenhouseErr, leverErr, ashbyErr, jobicyErr, noneErr); err != nil {
		return Settings{}, err
	}
	return config, nil
}

func loadDatabaseURL(value string) (string, error) {
	refusal := fmt.Errorf("DATABASE_URL must have the form %s", databaseURLForm)
	if value == "" {
		return "", fmt.Errorf("DATABASE_URL is required, in the form %s", databaseURLForm)
	}
	scheme, _, found := strings.Cut(value, "://")
	if !found || (scheme != "postgresql" && scheme != "postgres") {
		return "", refusal
	}
	if _, err := pgx.ParseConfig(value); err != nil {
		return "", refusal // the driver's message can quote the URL, password included
	}
	return value, nil
}

// loadList reads one source's list, or nothing when the setting is empty. Two
// names written alike are one name given twice.
func loadList(setting string, listed entry, getenv func(string) string) ([]string, error) {
	value := getenv(setting)
	if strings.TrimSpace(value) == "" {
		return nil, nil
	}
	var names []string
	for part := range strings.SplitSeq(value, ",") {
		typed := strings.TrimSpace(part)
		if !listed.shape.MatchString(typed) {
			return nil, fmt.Errorf("%s: the %s %q does not match %s", setting, listed.kind, typed, listed.shape)
		}
		name := listed.written(typed)
		if slices.Contains(names, name) {
			return nil, fmt.Errorf("%s names the %s %q more than once", setting, listed.kind, name)
		}
		names = append(names, name)
	}
	return names, nil
}
