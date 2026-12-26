import { fieldsOf } from './checks.ts'
import type { components } from './schema.ts'

type NoSuchLeadBody = components['schemas']['LeadNotThere']

// What the backend says of a posting the person has nothing on, and not of a
// route that is not there. Its type is the backend's own sentence, so another
// wording of it fails the type check here.
const NO_SUCH_LEAD: NoSuchLeadBody['detail'] = 'no such lead'

/** What to show when a mark or a star was answered that there is no such lead. */
export const NO_LONGER_A_LEAD = 'That was not saved: this job is no longer among your leads.'

/** Whether the service answered that the posting is none of the person's leads. */
export function isNoSuchLead(status: number, body: unknown): boolean {
  return status === 404 && fieldsOf<NoSuchLeadBody>(body)?.detail === NO_SUCH_LEAD
}
