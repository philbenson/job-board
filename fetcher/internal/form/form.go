// Package form counts the written answers a job's application form asks for. It
// knows no source: each source's reader puts its form in the terms here.
//
// A written answer is a required question that a person has to write the answer
// to: every field of it they see is a box for text or takes a file. One that also
// takes a choice is not. A written answer is long when it has a box of several
// lines, which is the form's own difference and not a guess from its wording, or
// when it takes a file, whatever box stands beside it: a writing sample or a case
// study is more work than a paragraph.
//
// A question that asks for a name, a contact detail, an address, a link, a
// resume or a cover letter is not one, whether it has a box or takes a file. The
// label alone decides that, and only when every word of it is known: see
// contactWords. So the count errs high: a label in another language, or with one
// word the lists lack, counts as a written answer, which can hide that a form is
// short. It errs low only for a label made of known words alone that asks for
// writing all the same, such as "What is the current state of your portfolio?"
//
// No stored count changes with the rule. A form is read again only when its job
// changes, so a change here, to a word or to a kind of field a source's reader
// knows, comes with a database revision that empties posting_forms. Every form is
// then due again.
package form

import (
	"slices"
	"strings"
	"unicode"
)

// Field is the kind of one field of a question.
type Field int

const (
	Unknown   Field = iota // a kind the source's documentation does not name
	ShortText              // a box of one line
	LongText               // a box of several lines
	File
	Choice
	Hidden // filled in by the page, and never seen
)

// Question is one question of a form. It holds every field of its own, any one
// of which may answer it.
type Question struct {
	Label    string
	Required bool
	Fields   []Field
}

// Counts is how many written answers a form asks for, and how many of those are
// long.
type Counts struct {
	Written, Long int
}

// Count counts a form's written answers, or returns nil when they are unknown:
// a required question has a field of a kind nobody has named, or no field at
// all, or there is no question, since a real form asks at least for a name.
func Count(questions []Question) *Counts {
	if len(questions) == 0 {
		return nil
	}
	var counts Counts
	for _, question := range questions {
		if !question.Required {
			continue
		}
		has := map[Field]bool{}
		for _, field := range question.Fields {
			has[field] = true
		}
		switch {
		case len(has) == 0 || has[Unknown]:
			return nil
		case has[Choice] || !has[ShortText] && !has[LongText] && !has[File] || asksForContact(question.Label):
			continue
		}
		counts.Written++
		if has[LongText] || has[File] {
			counts.Long++
		}
	}
	return &counts
}

// contactWords are the words of a label that asks for a name, a contact detail,
// an address, a link, a resume or a cover letter, and smallWords those that may
// stand among them. A label asks for one of those only when every word of it is
// in one list or the other, and at least one is a contact word. "Name a project
// you are proud of" has three words that are in neither.
//
// A word belongs here only if the questions that can be made of it and the others
// here still ask for nothing to be written. One that asks for nothing only in
// some company is in knownWith too. A change to either comes with a revision that
// empties the stored counts, as the package's comment says.
var (
	contactWords = words(`
		name names first last middle full legal preferred given family surname nickname
		email mail phone telephone mobile cell number contact
		address street city town state province region county country zip postal postcode area code location
		link links url urls website site web page profile portfolio linkedin github gitlab
		resume résumé cv cover letter`)
	smallWords = words(`your you please the a an to and or of is what enter provide current home personal e
		upload attach attached file pdf doc docx`)
)

// knownWith are the contact words that are known only in a label that also says
// one of these, its words side by side. "Cover letter" asks for nothing to be
// written and "Personal letter" does, as "LinkedIn profile" and "Personal
// profile" do. A code has to follow its word at once, since "Upload your code
// (zip)" asks for a program.
var knownWith = map[string][]string{
	"letter":  {"cover letter"},
	"code":    {"zip code", "postal code", "country code", "area code"},
	"area":    {"area code"},
	"profile": {"linkedin", "github", "gitlab", "link", "links", "url", "urls", "website"},
}

func words(list string) map[string]bool {
	set := map[string]bool{}
	for _, word := range strings.Fields(list) {
		set[word] = true
	}
	return set
}

func asksForContact(label string) bool {
	said := strings.FieldsFunc(strings.ToLower(label), func(r rune) bool {
		return !unicode.IsLetter(r) && !unicode.IsDigit(r)
	})
	whole := " " + strings.Join(said, " ") + " "
	contact := false
	for _, word := range said {
		if !contactWords[word] && !smallWords[word] {
			return false
		}
		if company, limited := knownWith[word]; limited && !slices.ContainsFunc(company, func(with string) bool {
			return strings.Contains(whole, " "+with+" ")
		}) {
			return false
		}
		contact = contact || contactWords[word]
	}
	return contact
}
