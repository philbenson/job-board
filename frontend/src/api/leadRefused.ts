import { fieldsOf } from './checks.ts'
import type { components } from './schema.ts'

type NoSuchLeadBody = components['schemas']['LeadNotThere']

// The backend says this of a posting the person has nothing on, and something else of a
// route that is not there.
const NO_SUCH_LEAD: NoSuchLeadBody['detail'] = 'no such lead'

export const NO_LONGER_A_LEAD = 'That was not saved: this job is no longer among your leads.'

export function isNoSuchLead(status: number, body: unknown): boolean {
  return status === 404 && fieldsOf<NoSuchLeadBody>(body)?.detail === NO_SUCH_LEAD
}
