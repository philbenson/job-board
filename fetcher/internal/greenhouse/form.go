package greenhouse

import (
	"cmp"
	"context"
	"encoding/json"
	"net/url"

	"github.com/philbenson/job-board/fetcher/internal/feed"
	"github.com/philbenson/job-board/fetcher/internal/form"
)

// maxFormBytes caps the answer about one job: its description and its form, where
// a board's answer holds every job.
const maxFormBytes = 1 << 20

// fieldKinds are the kinds of field the API's documentation names (read on
// 2026-12-24). Any other is form.Unknown, the zero value. A change here reaches a
// form already stored only with a revision that empties posting_forms, as package
// form says.
var fieldKinds = map[string]form.Field{
	"input_text":                form.ShortText,
	"textarea":                  form.LongText,
	"input_file":                form.File,
	"input_hidden":              form.Hidden,
	"multi_value_single_select": form.Choice,
	"multi_value_multi_select":  form.Choice,
}

// jobForm is the part of the API's answer about one job that says what its form
// asks for. The answer keeps four more kinds of question apart, and none can ask
// for a written answer: location_questions is where the person lives, a contact
// detail, while compliance, demographic_questions and data_compliance are
// choices and consents.
type jobForm struct {
	Questions []struct {
		Label    string `json:"label"`
		Required *bool  `json:"required"` // a pointer, so a question that does not say is told apart
		Fields   []struct {
			Type string `json:"type"`
		} `json:"fields"`
	} `json:"questions"`
}

// Form asks for one job's application form and counts its written answers. They
// are nil when the answer holds no form that can be read. An error means there
// was no such answer, and is one of package feed's.
func (c Client) Form(ctx context.Context, board, id string) (*form.Counts, error) {
	getter := feed.Getter{Timeout: c.Timeout, MaxBodyBytes: maxFormBytes}
	body, err := getter.Get(ctx, cmp.Or(c.BaseURL, DefaultBaseURL)+
		"/v1/boards/"+url.PathEscape(board)+"/jobs/"+url.PathEscape(id)+"?questions=true")
	if err != nil {
		return nil, err
	}
	return countForm(body), nil
}

// countForm is nil for an answer that is not in the documented shape. A question
// that does not say whether it is required is not, and taking it for optional
// would make the form look shorter than it may be.
func countForm(body []byte) *form.Counts {
	var decoded jobForm
	if json.Unmarshal(body, &decoded) != nil {
		return nil
	}
	questions := make([]form.Question, len(decoded.Questions))
	for i, question := range decoded.Questions {
		if question.Required == nil {
			return nil
		}
		questions[i] = form.Question{Label: question.Label, Required: *question.Required}
		for _, field := range question.Fields {
			questions[i].Fields = append(questions[i].Fields, fieldKinds[field.Type])
		}
	}
	return form.Count(questions)
}
