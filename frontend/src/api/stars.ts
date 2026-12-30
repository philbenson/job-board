import { isNoSuchLead, NO_LONGER_A_LEAD } from './leadRefused.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
import type { paths } from './schema.ts'

type StarRoute = paths['/stars/{posting_id}']

const SAVED: keyof StarRoute['put']['responses'] & keyof StarRoute['delete']['responses'] = 204

/**
 * "saved" also when it already was so, as after the same change in another tab. Refused
 * when the posting is no lead of the person's.
 */
export function starLead(
  getToken: GetToken,
  postingId: number,
  starred: boolean,
  signal: AbortSignal,
): Promise<Outcome<'saved' | Refused>> {
  return request({
    getToken,
    path: `/stars/${postingId}`,
    method: starred ? 'PUT' : 'DELETE',
    signal,
    read: (status, body) => {
      if (status === SAVED) {
        return 'saved'
      }
      return isNoSuchLead(status, body) ? { refused: NO_LONGER_A_LEAD } : null
    },
  })
}
