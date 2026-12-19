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

const (
	databaseURLForm = "postgresql://user:password@host:port/database"
	namePattern     = `^[a-z0-9][a-z0-9_-]{0,99}$`
)

// listName is the shape of a board's name, whichever source it is on, and of
// Jobicy's name for a place. Holding names to it keeps a board a single path
// segment of the feed's URL, and a place a single entry of Jobicy's filter.
// infra/app/variables.tf repeats it, to refuse a name before it is deployed.
var listName = regexp.MustCompile(namePattern)

// Settings is what one run of the fetcher needs.
type Settings struct {
	DatabaseURL string // the plain postgresql:// or postgres:// form; carries a password, so never printed
	// What to read from each source, in the order given. At least one list is
	// not empty.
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
	config.GreenhouseBoards, greenhouseErr = loadList("GREENHOUSE_BOARDS", "board", getenv)
	config.LeverBoards, leverErr = loadList("LEVER_BOARDS", "board", getenv)
	config.AshbyBoards, ashbyErr = loadList("ASHBY_BOARDS", "board", getenv)
	config.JobicyPlaces, jobicyErr = loadList("JOBICY_GEO", "place", getenv)
	if strings.TrimSpace(getenv("GREENHOUSE_BOARDS")+getenv("LEVER_BOARDS")+getenv("ASHBY_BOARDS")+getenv("JOBICY_GEO")) == "" {
		noneErr = fmt.Errorf("at least one of GREENHOUSE_BOARDS, LEVER_BOARDS, ASHBY_BOARDS and JOBICY_GEO is required: "+
			"a comma-separated list of boards, or of Jobicy's places, each matching %s", namePattern)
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

// loadList reads one source's list, or nothing when the setting is empty. Kind
// is what the setting lists, as a refusal calls it: a board or a place.
func loadList(setting, kind string, getenv func(string) string) ([]string, error) {
	value := getenv(setting)
	if strings.TrimSpace(value) == "" {
		return nil, nil
	}
	var names []string
	for entry := range strings.SplitSeq(value, ",") {
		name := strings.TrimSpace(entry)
		if !listName.MatchString(name) {
			return nil, fmt.Errorf("%s: the %s %q does not match %s", setting, kind, name, namePattern)
		}
		if slices.Contains(names, name) {
			return nil, fmt.Errorf("%s names the %s %q more than once", setting, kind, name)
		}
		names = append(names, name)
	}
	return names, nil
}
