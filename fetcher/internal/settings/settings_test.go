package settings

import (
	"reflect"
	"slices"
	"strings"
	"testing"
)

const goodURL = "postgresql://job_board:s3cret@db.example.com:5432/job_board"

// listSettings is every setting that says what to read. Any one is enough.
var listSettings = []string{"GREENHOUSE_BOARDS", "LEVER_BOARDS", "ASHBY_BOARDS", "JOBICY_GEO"}

func environment(values map[string]string) func(string) string {
	return func(key string) string { return values[key] }
}

func TestLoadReadsEachSourcesList(t *testing.T) {
	got, err := Load(environment(map[string]string{
		"DATABASE_URL":      goodURL,
		"GREENHOUSE_BOARDS": " ottermere , larkspur-ferry,quill_2 ",
		"LEVER_BOARDS":      "larkspur",
		"ASHBY_BOARDS":      "quillfeather, ottermere",
		"JOBICY_GEO":        "usa, united-arab-emirates",
	}))
	if err != nil {
		t.Fatalf("Load: %v", err)
	}
	want := Settings{
		DatabaseURL:      goodURL,
		GreenhouseBoards: []string{"ottermere", "larkspur-ferry", "quill_2"},
		LeverBoards:      []string{"larkspur"},
		AshbyBoards:      []string{"quillfeather", "ottermere"}, // a name may be on two sources
		JobicyPlaces:     []string{"usa", "united-arab-emirates"},
	}
	if !reflect.DeepEqual(got, want) {
		t.Errorf("Load gave %+v, want %+v", got, want)
	}
}

func TestLoadNeedsOneSourcesListOnly(t *testing.T) {
	for _, name := range listSettings {
		got, err := Load(environment(map[string]string{"DATABASE_URL": goodURL, name: "ottermere"}))
		if err != nil {
			t.Errorf("%s alone: %v", name, err)
		}
		if all := slices.Concat(got.GreenhouseBoards, got.LeverBoards, got.AshbyBoards, got.JobicyPlaces); !slices.Equal(all, []string{"ottermere"}) {
			t.Errorf("%s alone gave %q", name, all)
		}
	}
}

func TestLoadAcceptsThePostgresSchemeHostsHandOut(t *testing.T) {
	_, err := Load(environment(map[string]string{
		"DATABASE_URL":      "postgres://job_board:s3cret@db.example.com/job_board",
		"GREENHOUSE_BOARDS": "ottermere",
	}))
	if err != nil {
		t.Errorf("Load: %v", err)
	}
}

func TestLoadRefusesABadDatabaseURLByNameWithoutQuotingIt(t *testing.T) {
	cases := map[string]string{
		"missing":                   "",
		"keyword form":              "host=db.example.com user=job_board password=s3cret",
		"another scheme":            "mysql://job_board:s3cret@db.example.com/job_board",
		"the Python driver's":       "postgresql+psycopg://job_board:s3cret@db.example.com/job_board",
		"a port that is not number": "postgresql://job_board:s3cret@db.example.com:port/job_board",
	}
	for name, value := range cases {
		t.Run(name, func(t *testing.T) {
			_, err := Load(environment(map[string]string{"DATABASE_URL": value, "GREENHOUSE_BOARDS": "ottermere"}))
			if err == nil {
				t.Fatal("Load accepted it")
			}
			message := err.Error()
			if !strings.Contains(message, "DATABASE_URL") || !strings.Contains(message, "postgresql://user:password@host:port/database") {
				t.Errorf("the message %q does not name the setting and its form", message)
			}
			if strings.Contains(message, "s3cret") {
				t.Errorf("the message %q quotes the password", message)
			}
		})
	}
}

func TestLoadRefusesNoBoardsAtAllNamingEverySetting(t *testing.T) {
	for _, value := range []string{"", "  "} {
		_, err := Load(environment(map[string]string{"DATABASE_URL": goodURL, "GREENHOUSE_BOARDS": value, "ASHBY_BOARDS": value}))
		if err == nil {
			t.Fatalf("Load accepted %q for every list", value)
		}
		for _, name := range listSettings {
			if !strings.Contains(err.Error(), name) {
				t.Errorf("the message %q does not name %s", err, name)
			}
		}
	}
}

func TestLoadRefusesABadBoardTokenQuotingIt(t *testing.T) {
	cases := map[string]string{
		"capitals":            "Ottermere",
		"a slash":             "otter/mere",
		"a leading hyphen":    "-ottermere",
		"a space inside":      "otter mere",
		"an empty entry":      "ottermere,,larkspur",
		"only empty entries":  ",",
		"over 100 characters": strings.Repeat("a", 101),
	}
	for name, value := range cases {
		for _, setting := range listSettings {
			t.Run(setting+" "+name, func(t *testing.T) {
				_, err := Load(environment(map[string]string{"DATABASE_URL": goodURL, setting: value}))
				if err == nil {
					t.Fatal("Load accepted it")
				}
				message := err.Error()
				if !strings.Contains(message, setting) || !strings.Contains(message, `^[a-z0-9][a-z0-9_-]{0,99}$`) {
					t.Errorf("the message %q does not name the setting and the pattern", message)
				}
				if bad := strings.Split(value, ",")[0]; !strings.Contains(name, "empty") && !strings.Contains(message, `"`+bad+`"`) {
					t.Errorf("the message %q does not quote the token", message)
				}
			})
		}
	}
}

func TestLoadAcceptsATokenOfExactlyOneHundredCharacters(t *testing.T) {
	token := strings.Repeat("a", 100)
	got, err := Load(environment(map[string]string{"DATABASE_URL": goodURL, "GREENHOUSE_BOARDS": token}))
	if err != nil || !slices.Equal(got.GreenhouseBoards, []string{token}) {
		t.Errorf("Load gave %q and %v", got.GreenhouseBoards, err)
	}
}

func TestLoadRefusesABoardNamedTwice(t *testing.T) {
	_, err := Load(environment(map[string]string{"DATABASE_URL": goodURL, "GREENHOUSE_BOARDS": "ottermere,larkspur, ottermere"}))
	if err == nil || !strings.Contains(err.Error(), `"ottermere"`) {
		t.Errorf("error %v, want one quoting the repeated board", err)
	}
}

func TestLoadCallsAPlaceAPlaceWhenItRefusesOne(t *testing.T) {
	for value, want := range map[string]string{
		"USA":     `JOBICY_GEO: the place "USA" does not match`,
		"usa,usa": `JOBICY_GEO names the place "usa" more than once`,
	} {
		_, err := Load(environment(map[string]string{"DATABASE_URL": goodURL, "JOBICY_GEO": value}))
		if err == nil || !strings.Contains(err.Error(), want) {
			t.Errorf("error %v, want one saying %q", err, want)
		}
	}
}

func TestLoadReportsEverySettingThatIsWrong(t *testing.T) {
	_, err := Load(environment(map[string]string{}))
	if err == nil || !strings.Contains(err.Error(), "DATABASE_URL") || !strings.Contains(err.Error(), "GREENHOUSE_BOARDS") {
		t.Errorf("error %v, want the database and the boards named", err)
	}

	_, err = Load(environment(map[string]string{"DATABASE_URL": goodURL, "LEVER_BOARDS": "Larkspur", "ASHBY_BOARDS": "Quill"}))
	if err == nil || !strings.Contains(err.Error(), `"Larkspur"`) || !strings.Contains(err.Error(), `"Quill"`) {
		t.Errorf("error %v, want both bad boards quoted", err)
	}
}
