import { fieldsOf } from './checks.ts'
import { isNoSuchLead } from './leadRefused.ts'
import { isMark } from './marks.ts'
import type { paths } from './schema.ts'

type StandingRoute = paths['/leads/{posting_id}/standing']['get']

/** Whether a lead is marked, and as what, and whether it is starred, as the service has it now. */
export type Standing = StandingRoute['responses'][200]['content']['application/json']

const LEADS_URL = '/api/leads'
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
    if (isNoSuchLead(response.status, body)) {
      return NOTHING_ON_IT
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
