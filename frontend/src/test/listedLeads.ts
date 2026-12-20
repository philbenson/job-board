import type { ListedLead } from '../api/leads.ts'
import { leadWith } from './markAnswers.ts'

/** A lead as the list gives it, not starred, with any field replaced. */
export function listedLeadWith(fields: Partial<ListedLead> = {}): ListedLead {
  return { ...leadWith(fields), starred: false, ...fields }
}
