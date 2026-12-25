import { fieldsOf } from './checks.ts'
import { isNoSuchLead } from './leadRefused.ts'
import { isMark } from './marks.ts'
import { type GetToken, type Outcome, request } from './request.ts'
import type { paths } from './schema.ts'

type StandingRoute = paths['/leads/{posting_id}/standing']['get']

/** Whether a lead is marked, and as what, and whether it is starred, as the service has it now. */
export type Standing = StandingRoute['responses'][200]['content']['application/json']

const NOTHING_ON_IT: Standing = { mark: null, starred: false }

/**
 * How one of the person's leads stands, on every board that lists its job. A
 * posting they have nothing on, not even a rating, is not marked or starred.
 */
export function readStanding(
  getToken: GetToken,
  postingId: number,
  signal: AbortSignal,
): Promise<Outcome<Standing>> {
  return request({
    getToken,
    path: `/leads/${postingId}/standing`,
    signal,
    read: (status, body) => {
      if (isNoSuchLead(status, body)) {
        return NOTHING_ON_IT
      }
      return status === 200 && isStanding(body) ? body : null
    },
  })
}

function isStanding(body: unknown): body is Standing {
  const fields = fieldsOf<Standing>(body)
  return (
    fields !== null &&
    (fields.mark === null || isMark(fields.mark)) &&
    typeof fields.starred === 'boolean'
  )
}
