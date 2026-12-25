package sources

import (
	"context"
	"errors"
	"reflect"
	"regexp"
	"slices"
	"strings"
	"testing"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/run"
	"github.com/philbenson/job-board/fetcher/internal/settings"
	"github.com/philbenson/job-board/fetcher/internal/testdb"
)

// No other source documents a public address for a job's application form (read on
// 2026-12-24).
func TestAsksOnlyGreenhouseForApplicationForms(t *testing.T) {
	var readers []string
	for _, source := range (Clients{}).Configured(settings.Settings{}) {
		if source.Forms != nil {
			readers = append(readers, source.Name)
		}
	}
	if want := []string{"greenhouse"}; !slices.Equal(readers, want) {
		t.Errorf("sources with a reader of forms: %q, want %q", readers, want)
	}
}

func TestMain(m *testing.M) {
	testdb.Main(m)
}

var quoted = regexp.MustCompile(`'([^']+)'`)

// A link on a source the fetcher does not know fails every run until the link is
// removed. The other way round is allowed: no link can name Jobicy.
func TestEverySourceALinkMayNameIsOneTheFetcherReads(t *testing.T) {
	ctx := context.Background()
	conn := testdb.Connect(t)
	var check string // as the server words it: CHECK ((source = ANY (ARRAY['greenhouse'::text, ...])))
	if err := conn.QueryRow(ctx, `
		SELECT pg_get_constraintdef(oid) FROM pg_constraint
		WHERE conrelid = 'pasted_links'::regclass AND conname = 'ck_pasted_links_source_is_known'`).Scan(&check); err != nil {
		t.Fatal(err)
	}
	allowed := quoted.FindAllStringSubmatch(check, -1)
	if len(allowed) == 0 {
		t.Fatalf("found no source in the table's check, %s", check)
	}

	known := Clients{}.Configured(settings.Settings{})
	for _, name := range allowed {
		if !slices.ContainsFunc(known, func(s run.Source) bool { return s.Name == name[1] }) {
			t.Errorf("a link may name %q, which the fetcher does not read", name[1])
		}
	}
}

// A test that forgot an address would otherwise ask the source itself. The
// context has already ended, so that nothing is asked even where the check is
// missing, which then shows as the context's own error.
func TestAClientGivenNoAddressRefusesBeforeItAsksAnyone(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	refused := func(name string, err error) {
		t.Helper()
		if !errors.Is(err, feed.ErrRequest) || errors.Is(err, context.Canceled) {
			t.Errorf("%s: error %v, want a refusal for want of an address", name, err)
		}
	}
	for _, source := range (Clients{}).Configured(settings.Settings{JobicyPlaces: []string{"usa"}}) {
		_, err := source.Feed.Fetch(ctx, "ottermere")
		refused(source.Name, err)
		if source.Forms != nil {
			_, err := source.Forms.Form(ctx, "ottermere", "1001")
			refused(source.Name+"'s forms", err)
		}
		if source.Status != nil {
			_, err := source.Status.Statuses(ctx, []string{"4001"})
			refused(source.Name+"'s statuses", err)
		}
	}
}

// Each client's address is read and never asked.
func TestThePublicClientsAllHaveAnAddress(t *testing.T) {
	clients := reflect.ValueOf(Public())
	for i := range clients.NumField() {
		if address := clients.Field(i).FieldByName("BaseURL").String(); !strings.HasPrefix(address, "https://") {
			t.Errorf("%s would be asked at %q, want an address over https", clients.Type().Field(i).Name, address)
		}
	}
}
