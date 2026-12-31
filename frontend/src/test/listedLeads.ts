import type { ListedLead } from '../api/leads.ts'
import { leadWith } from './markAnswers.ts'

export function listedLeadWith(fields: Partial<ListedLead> = {}): ListedLead {
  return {
    ...leadWith(fields),
    starred: false,
    quick_apply: null,
    has_brief: false,
    has_resume: false,
    changed_since_rated: false,
    still_weighing: null,
    noted: false,
    ...fields,
  }
}
