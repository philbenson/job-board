import { fieldsOf } from './checks.ts'
import { isMark } from './marks.ts'
import type { paths } from './schema.ts'

type StandingRoute = paths['/leads/{posting_id}/standing']['get']

/** Whether a lead is marked, and as what, and whether it is starred, as the service has it now. */
export type Standing = StandingRoute['responses'][200]['content']['application/json']

const LEADS_URL = '/api/leads'
// What the backend says of a posting the person has nothing on, and not of a
// route that is not there.
const NO_SUCH_LEAD = 'no such lead'
const NOTHING_ON_IT: Standing = { mark: null, starred: false }

/**
 * How one of the person's leads stands, on every board that lists its job. A
 * posting they have nothing on, not even a rating, is not marked or starred.
 * "unavailable" for any other answer but a 200 with a body inside the contract,
 * and for a failed request. Never rejects; the caller sets the time limit.
 */
export async function readStanding(
  token: string,
  postingId: number,
  signal: AbortSignal,
): Promise<Standing | 'unavailable'> {
  try {
    const response = await fetch(`${LEADS_URL}/${postingId}/standing`, {
      headers: { Authorization: `Bearer ${token}` },
      signal,
    })
    const body: unknown = await response.json()
    if (response.status === 404) {
      const detail = fieldsOf<{ detail: string }>(body)?.detail
      return detail === NO_SUCH_LEAD ? NOTHING_ON_IT : 'unavailable'
    }
    return response.status === 200 && isStanding(body) ? body : 'unavailable'
  } catch {
    return 'unavailable'
  }
}

function isStanding(body: unknown): body is Standing {
  const fields = fieldsOf<Standing>(body)
  return (
    fields !== null &&
    (fields.mark === null || isMark(fields.mark)) &&
    typeof fields.starred === 'boolean'
  )
}
