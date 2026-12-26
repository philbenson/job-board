package store

import (
	"context"
	"go/ast"
	"go/parser"
	"go/token"
	"path/filepath"
	"regexp"
	"slices"
	"strconv"
	"testing"
)

// The backend makes the tables, and their checks say which codes a column takes.
// A code here that a check refuses would fail a whole board's fetch, and one that
// only the check has is a code the fetcher was not told of.
func TestTheTablesTakeExactlyTheCodesWritten(t *testing.T) {
	s := open(t)
	for _, test := range []struct{ check, dir, typeName string }{
		{"ck_postings_workplace", "../posting", "Workplace"},
		{"ck_fetch_runs_outcome", ".", "Outcome"},
	} {
		t.Run(test.check, func(t *testing.T) {
			var check string
			err := s.conn.QueryRow(context.Background(),
				"SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = $1",
				test.check).Scan(&check)
			if err != nil {
				t.Fatal(err)
			}
			var taken []string
			for _, quoted := range regexp.MustCompile(`'([^']+)'`).FindAllStringSubmatch(check, -1) {
				taken = append(taken, quoted[1])
			}
			slices.Sort(taken)
			if written := codesOf(t, test.dir, test.typeName); !slices.Equal(written, taken) {
				t.Errorf("the code writes %q, and the table takes %q", written, taken)
			}
		})
	}
}

// codesOf reads from the source in dir every constant declared with the type, so that
// a new one needs no line here. The empty one is left out: it is stored as NULL.
func codesOf(t *testing.T, dir, typeName string) []string {
	t.Helper()
	paths, err := filepath.Glob(filepath.Join(dir, "*.go"))
	if err != nil {
		t.Fatal(err)
	}
	var codes []string
	for _, path := range paths {
		file, err := parser.ParseFile(token.NewFileSet(), path, nil, parser.SkipObjectResolution)
		if err != nil {
			t.Fatal(err)
		}
		ast.Inspect(file, func(node ast.Node) bool {
			spec, ok := node.(*ast.ValueSpec)
			if !ok {
				return true
			}
			if named, ok := spec.Type.(*ast.Ident); !ok || named.Name != typeName {
				return true
			}
			for _, value := range spec.Values {
				if literal, ok := value.(*ast.BasicLit); ok {
					code, err := strconv.Unquote(literal.Value)
					if err != nil {
						t.Fatal(err)
					}
					if code != "" {
						codes = append(codes, code)
					}
				}
			}
			return true
		})
	}
	slices.Sort(codes)
	return codes
}
