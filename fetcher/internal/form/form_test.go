package form

import "testing"

func asked(label string, fields ...Field) Question {
	return Question{Label: label, Required: true, Fields: fields}
}

func optional(label string, fields ...Field) Question {
	return Question{Label: label, Fields: fields}
}

// The questions most forms open with, none of them a written answer.
func opening() []Question {
	return []Question{
		asked("First Name", ShortText),
		asked("Last Name", ShortText),
		asked("Email", ShortText),
		asked("Resume/CV", File, LongText),
	}
}

func TestCountsTheRequiredQuestionsThatHaveToBeWritten(t *testing.T) {
	cases := []struct {
		name  string
		added []Question
		want  Counts
	}{
		{"nothing past the opening questions", nil, Counts{}},
		{"a required one-line box", []Question{asked("Why otters?", ShortText)}, Counts{Written: 1}},
		{"a required long box", []Question{asked("Why otters?", LongText)}, Counts{Written: 1, Long: 1}},
		{"an optional long box", []Question{optional("Why otters?", LongText)}, Counts{}},
		{"a one-line box and a long box in one question",
			[]Question{asked("Why otters?", ShortText, LongText)}, Counts{Written: 1, Long: 1}},
		{"a long box or a file", []Question{asked("Share some work", File, LongText)}, Counts{Written: 1, Long: 1}},
		{"a one-line box or a file", []Question{asked("Share some work", File, ShortText)}, Counts{Written: 1, Long: 1}},
		{"a one-line box or a choice", []Question{asked("How did you hear of us?", Choice, ShortText)}, Counts{}},
		{"a file alone", []Question{asked("Writing sample", File)}, Counts{Written: 1, Long: 1}},
		{"a file whose label says nothing of it", []Question{asked("Upload a file", File)}, Counts{Written: 1, Long: 1}},
		{"an optional file", []Question{optional("Writing sample", File)}, Counts{}},
		{"a file or a choice", []Question{asked("Writing sample", File, Choice)}, Counts{}},
		{"a hidden field beside a file", []Question{asked("Writing sample", Hidden, File)}, Counts{Written: 1, Long: 1}},
		{"a resume and a cover letter, each a file",
			[]Question{asked("Attach your resume (PDF)", File), asked("Cover Letter", File, LongText)}, Counts{}},
		{"a choice alone", []Question{asked("Can you lift an otter?", Choice)}, Counts{}},
		{"a hidden field alone", []Question{asked("Campaign", Hidden)}, Counts{}},
		{"a hidden field beside a long box", []Question{asked("Why otters?", Hidden, LongText)}, Counts{Written: 1, Long: 1}},
		{"a name in a long box", []Question{asked("Your full name", LongText)}, Counts{}},
		{"a cover letter with no file beside it", []Question{asked("Cover Letter", LongText)}, Counts{}},
		{"an optional question of a kind nobody named", []Question{optional("Draw an otter", Unknown)}, Counts{}},
		{"several", []Question{
			asked("Why otters?", LongText), asked("Years beside a river", ShortText), asked("Why now?", LongText),
			optional("Anything else?", LongText),
		}, Counts{Written: 3, Long: 2}},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			got := Count(append(opening(), c.added...))
			if got == nil || *got != c.want {
				t.Errorf("counted %+v, want %+v", got, c.want)
			}
		})
	}
}

func TestAFormThatCannotBeReadWholeIsUnknown(t *testing.T) {
	cases := []struct {
		name      string
		questions []Question
	}{
		{"no questions", nil},
		{"a required question of a kind nobody named", append(opening(), asked("Draw an otter", Unknown))},
		{"one such kind beside a file", append(opening(), asked("Draw an otter", File, Unknown))},
		{"a required question with no field to answer it in", append(opening(), asked("Why otters?"))},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			if got := Count(c.questions); got != nil {
				t.Errorf("counted %+v, want the form unknown", *got)
			}
		})
	}
}

func TestALabelMadeOnlyOfContactWordsIsNotAWrittenAnswer(t *testing.T) {
	for _, label := range []string{
		"First Name", "Preferred first name", "What is your full legal name?", "Surname *",
		"Email", "E-mail address", "Please enter your phone number", "Mobile",
		"City and state", "Zip/Postal Code", "Your home address", "Country", "Location",
		"Country code", "Area code", "Phone number and area code", "Profile URL", "Link to your profile",
		"Current location", "Personal email", "Upload your CV (PDF, DOC or DOCX)", "Please attach a cover letter",
		"LinkedIn profile URL", "LinkedIn Profile", "GitHub", "Website", "Link to your portfolio",
		"Resume", "Your résumé", "CV", "Cover Letter", "PLEASE ENTER YOUR CITY",
	} {
		if got := Count([]Question{asked(label, LongText)}); got == nil || *got != (Counts{}) {
			t.Errorf("%q counted as %+v, want no written answer", label, got)
		}
	}
}

func TestOneOtherWordMakesALabelAWrittenAnswer(t *testing.T) {
	for _, label := range []string{
		"Name a project you are proud of", "Describe your last address book", "Link to work you admire, and why",
		"How do you pronounce your name?", "Name of your current employer", "State your salary expectations",
		"Why this city?", "Email we should never send", "Cover letter in verse",
		"Profile", "Personal profile", "Please provide your personal profile", "Personal letter", "Please provide a letter",
		"What is the current state of your code?", "Upload your code (zip)", "Attach a zip file of your code",
		"What is your area?", "Upload a file", "Attached PDF",
		"Vorname", "名前", "", "  ", "Please", "What is your?", "*",
	} {
		if got := Count([]Question{asked(label, ShortText)}); got == nil || *got != (Counts{Written: 1}) {
			t.Errorf("%q counted as %+v, want one written answer", label, got)
		}
	}
}
