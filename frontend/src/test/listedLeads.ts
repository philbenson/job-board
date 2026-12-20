import type { ListedLead } from '../api/leads.ts'
import { leadWith } from './markAnswers.ts'

/** A lead as the list gives it, not starred and its form unknown, with any field replaced. */
export function listedLeadWith(fields: Partial<ListedLead> = {}): ListedLead {
  return { ...leadWith(fields), starred: false, quick_apply: null, ...fields }
}
