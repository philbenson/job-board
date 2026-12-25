import type { ListedLead } from '../api/leads.ts'
import { leadWith } from './markAnswers.ts'

/**
 * A lead as the list gives it, not starred, its form unknown and nothing written
 * about it, with any field replaced.
 */
export function listedLeadWith(fields: Partial<ListedLead> = {}): ListedLead {
  return {
    ...leadWith(fields),
    starred: false,
    quick_apply: null,
    has_brief: false,
    has_resume: false,
    changed_since_rated: false,
    ...fields,
  }
}
