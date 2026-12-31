import type { LeadsBody, ListedLead } from '../api/leads.ts'
import { leadWith } from './markAnswers.ts'

/** What the service answers with these leads, of a person who is weighing no job. */
export function leadsBody(leads: ListedLead[], more: Partial<LeadsBody> = {}): LeadsBody {
  return { leads, total: leads.length, weighing: false, ...more }
}

export function listedLeadWith(fields: Partial<ListedLead> = {}): ListedLead {
  return {
    ...leadWith(fields),
    closed_at: null,
    starred: false,
    quick_apply: null,
    has_brief: false,
    has_resume: false,
    changed_since_rated: false,
    still_weighing: null,
    noted: false,
    keeps_documents: false,
    ...fields,
  }
}
