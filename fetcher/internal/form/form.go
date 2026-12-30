// Package form counts the written answers a job's application form asks for. Each
// source's reader puts its form in the terms here.
//
// A written answer is a required question to which a person has to write the
// answer: every field of it they see is a box for text or takes a file, and none
// is a choice. It is long when it has a box of several lines, or when it takes a
// file, since a writing sample or a case study is more work than a paragraph.
//
// A question that asks for a name, a contact detail, an address, a link, a resume
// or a cover letter is not one. Its label alone decides that, and only when every
// word of it is known: see contactWords. So the count errs high: a label in
// another language, or with one word the lists lack, counts as a written answer.
// It errs low only for a label made of known words that asks for writing all the
// same, such as "What is the current state of your portfolio?"
//
// A form is read again only when its job changes, so no stored count follows a
// change to this rule, to a word here or to a kind of field a source's reader
// knows. Each such change comes with a database revision that empties
// posting_forms, after which every form is due again and a run reads 300 of them
// at most.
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

// Question is one question of a form, with all its fields, any one of which may
// answer it.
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

// Count counts a form's written answers. It returns nil when they are unknown: a
// required question has no field or one of a kind nobody has named, or there is
// no question at all, since a real form asks at least for a name.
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
// you are proud of" has words that are in neither.
//
// A word belongs here only if the questions that can be made of it and the others
// still ask for nothing to be written. One that does so only beside certain
// others is in knownWith too. A change to any of the three comes with a revision
// that empties the stored counts, as the package's comment says.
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
// written and "Personal letter" does. A code has to follow its word at once,
// since "Upload your code (zip)" asks for a program.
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
