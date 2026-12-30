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

func TestLoadWritesABoardsNameAsItsSourceFindsIt(t *testing.T) {
	const typed = "Ottermere.example, Larkspur_2.Example"
	got, err := Load(environment(map[string]string{
		"DATABASE_URL": goodURL, "GREENHOUSE_BOARDS": typed, "LEVER_BOARDS": typed, "ASHBY_BOARDS": typed,
	}))
	if err != nil {
		t.Fatalf("Load: %v", err)
	}
	small := []string{"ottermere.example", "larkspur_2.example"}
	want := Settings{
		DatabaseURL:      goodURL,
		GreenhouseBoards: small,
		LeverBoards:      []string{"Ottermere.example", "Larkspur_2.Example"},
		AshbyBoards:      small,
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

func TestLoadRefusesABadNameQuotingIt(t *testing.T) {
	cases := map[string]string{
		"a dot alone":         ".",
		"two dots":            "..",
		"a leading dot":       ".ottermere",
		"a leading hyphen":    "-ottermere",
		"a slash":             "otter/mere",
		"a percent sign":      "otter%2Fmere",
		"a question mark":     "otter?mere",
		"a number sign":       "otter#mere",
		"a letter not ASCII":  "ottermère",
		"a space inside":      "otter mere",
		"an empty entry":      "ottermere,,larkspur",
		"only empty entries":  ",",
		"over 100 characters": strings.Repeat("a", 101),
	}
	for name, value := range cases {
		for _, setting := range listSettings {
			pattern := `^[A-Za-z0-9][A-Za-z0-9._-]{0,99}$`
			if setting == "JOBICY_GEO" {
				pattern = `^[a-z0-9][a-z0-9_-]{0,99}$`
			}
			t.Run(setting+" "+name, func(t *testing.T) {
				_, err := Load(environment(map[string]string{"DATABASE_URL": goodURL, setting: value}))
				if err == nil {
					t.Fatal("Load accepted it")
				}
				message := err.Error()
				if !strings.Contains(message, setting) || !strings.Contains(message, pattern) {
					t.Errorf("the message %q does not name the setting and the pattern", message)
				}
				if bad := strings.Split(value, ",")[0]; !strings.Contains(name, "empty") && !strings.Contains(message, `"`+bad+`"`) {
					t.Errorf("the message %q does not quote the name", message)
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
	for _, value := range []string{"ottermere,larkspur, ottermere", "ottermere,Ottermere"} {
		for _, setting := range []string{"GREENHOUSE_BOARDS", "ASHBY_BOARDS"} {
			_, err := Load(environment(map[string]string{"DATABASE_URL": goodURL, setting: value}))
			if want := setting + ` names the board "ottermere" more than once`; err == nil || !strings.Contains(err.Error(), want) {
				t.Errorf("%s=%s: error %v, want one saying %q", setting, value, err, want)
			}
		}
	}
}

func TestLoadTakesTwoLetterCasesOfALeverNameForTwoBoards(t *testing.T) {
	got, err := Load(environment(map[string]string{"DATABASE_URL": goodURL, "LEVER_BOARDS": "Larkspur,larkspur"}))
	if err != nil || !slices.Equal(got.LeverBoards, []string{"Larkspur", "larkspur"}) {
		t.Errorf("Load gave %q and %v", got.LeverBoards, err)
	}
}

func TestLoadCallsAPlaceAPlaceWhenItRefusesOne(t *testing.T) {
	for value, want := range map[string]string{
		"USA":     `JOBICY_GEO: the place "USA" does not match`,
		"u.s.a":   `JOBICY_GEO: the place "u.s.a" does not match`,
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

	_, err = Load(environment(map[string]string{"DATABASE_URL": goodURL, "LEVER_BOARDS": ".larkspur", "ASHBY_BOARDS": "quill feather"}))
	if err == nil || !strings.Contains(err.Error(), `".larkspur"`) || !strings.Contains(err.Error(), `"quill feather"`) {
		t.Errorf("error %v, want both bad boards quoted", err)
	}
}
