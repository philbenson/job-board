import { fieldsOf } from './checks.ts'

// What the backend says of a posting the person has nothing on, and not of a
// route that is not there.
const NO_SUCH_LEAD = 'no such lead'

/** What to show when a change was answered a 401: no press can work until then. */
export const SIGN_IN_AGAIN = 'The service did not accept your sign-in. Sign in again.'

/** What to show when a mark or a star was answered that there is no such lead. */
export const NO_LONGER_A_LEAD = 'That was not saved: this job is no longer among your leads.'

/** Whether the service answered that the posting is none of the person's leads. */
export function isNoSuchLead(status: number, body: unknown): boolean {
  return status === 404 && fieldsOf<{ detail: string }>(body)?.detail === NO_SUCH_LEAD
}
