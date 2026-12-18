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
	boardPattern    = `^[a-z0-9][a-z0-9_-]{0,99}$`
)

// boardToken is the shape of a board's name, whichever source it is on.
// Holding names to it keeps each one a single path segment of the feed's URL.
var boardToken = regexp.MustCompile(boardPattern)

// Settings is what one run of the fetcher needs.
type Settings struct {
	DatabaseURL string // the plain postgresql:// or postgres:// form; carries a password, so never printed
	// Each source's boards in the order given. At least one list holds a board.
	GreenhouseBoards []string
	LeverBoards      []string
	AshbyBoards      []string
}

// Load reads DATABASE_URL and each source's list of boards through getenv. A
// source may be left out, but not every one. Each refusal names its setting
// and what it must be, and every bad setting is reported at once; a refusal
// never quotes the database URL.
func Load(getenv func(string) string) (Settings, error) {
	var config Settings
	var databaseErr, greenhouseErr, leverErr, ashbyErr, noneErr error
	config.DatabaseURL, databaseErr = loadDatabaseURL(getenv("DATABASE_URL"))
	config.GreenhouseBoards, greenhouseErr = loadBoards("GREENHOUSE_BOARDS", getenv)
	config.LeverBoards, leverErr = loadBoards("LEVER_BOARDS", getenv)
	config.AshbyBoards, ashbyErr = loadBoards("ASHBY_BOARDS", getenv)
	if strings.TrimSpace(getenv("GREENHOUSE_BOARDS")+getenv("LEVER_BOARDS")+getenv("ASHBY_BOARDS")) == "" {
		noneErr = fmt.Errorf("at least one of GREENHOUSE_BOARDS, LEVER_BOARDS and ASHBY_BOARDS is required: "+
			"a comma-separated list of board tokens, each matching %s", boardPattern)
	}
	if err := errors.Join(databaseErr, greenhouseErr, leverErr, ashbyErr, noneErr); err != nil {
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

// loadBoards reads one source's list, or no boards when the setting is empty.
func loadBoards(setting string, getenv func(string) string) ([]string, error) {
	value := getenv(setting)
	if strings.TrimSpace(value) == "" {
		return nil, nil
	}
	var boards []string
	for entry := range strings.SplitSeq(value, ",") {
		board := strings.TrimSpace(entry)
		if !boardToken.MatchString(board) {
			return nil, fmt.Errorf("%s: the board token %q does not match %s", setting, board, boardPattern)
		}
		if slices.Contains(boards, board) {
			return nil, fmt.Errorf("%s names the board %q more than once", setting, board)
		}
		boards = append(boards, board)
	}
	return boards, nil
}
