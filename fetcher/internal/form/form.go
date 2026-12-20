// Package form counts the written answers a job's application form asks for. It
// knows no source: each source's reader puts its form in the terms here.
//
// A written answer is a required question that only typing answers: every field
// of it a person sees is a box for text. One that also takes a file or a choice
// is not, so a resume or a cover letter, which take a file or text, never is. A
// written answer is long when it has a box of several lines, which is the form's
// own difference and not a guess from its wording.
//
// A question that asks for a name, a contact detail, an address, a link, a
// resume or a cover letter is not one either, whichever box it has. The label
// alone decides that, and only when every word of it is known: see contactWords.
// So the count errs high: a label in another language, or with one word the
// lists lack, counts as a written answer. That can hide that a form is short,
// and is never what makes a long one look short.
package form

import (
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
		case has[File] || has[Choice] || !has[ShortText] && !has[LongText] || asksForContact(question.Label):
			continue
		}
		counts.Written++
		if has[LongText] {
			counts.Long++
		}
	}
	return &counts
}

// contactWords are the words of a label that asks for a name, a contact detail,
// an address, a link, a resume or a cover letter, and smallWords those that may
// stand among them. A label asks for one of those only when every word of it is
// in one list or the other, and at least one is a contact word. "Name a project
// you are proud of" has four words that are in neither.
//
// Add a word only if the questions that can be made of it and the others here
// still ask for nothing to be written.
var (
	contactWords = words(`
		name names first last middle full legal preferred given family surname nickname
		email mail phone telephone mobile cell number contact
		address street city town state province region county country zip postal postcode code location
		link links url urls website site web page profile portfolio linkedin github gitlab
		resume résumé cv cover letter`)
	smallWords = words(`your you please the a an to and or of is what enter provide current home personal e`)
)

func words(list string) map[string]bool {
	set := map[string]bool{}
	for _, word := range strings.Fields(list) {
		set[word] = true
	}
	return set
}

func asksForContact(label string) bool {
	contact := false
	for _, word := range strings.FieldsFunc(strings.ToLower(label), func(r rune) bool {
		return !unicode.IsLetter(r) && !unicode.IsDigit(r)
	}) {
		if !contactWords[word] && !smallWords[word] {
			return false
		}
		contact = contact || contactWords[word]
	}
	return contact
}
