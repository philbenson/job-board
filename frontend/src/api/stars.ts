import { isNoSuchLead, NO_LONGER_A_LEAD, SIGN_IN_AGAIN } from './leadRefused.ts'
import type { paths } from './schema.ts'

type StarRoute = paths['/stars/{posting_id}']

/** What the route answers when the star is as asked, given or taken away. */
const SAVED: keyof StarRoute['put']['responses'] & keyof StarRoute['delete']['responses'] = 204

/** A refusal comes with a sentence to show the person. */
export type StarSaved = 'saved' | { refused: string } | 'unavailable'

const STARS_URL = '/api/stars'

/**
 * Stars one of the person's leads, or takes its star away; "saved" also when
 * it already was so, as after the same change in another tab. Refused when the
 * session has ended or the posting is no lead of theirs; after "unavailable" it may have changed all the same. Never rejects; the caller
 * sets the time limit.
 */
export async function starLead(
  token: string,
  postingId: number,
  starred: boolean,
  signal: AbortSignal,
): Promise<StarSaved> {
  try {
    const response = await fetch(`${STARS_URL}/${postingId}`, {
      method: starred ? 'PUT' : 'DELETE',
      headers: { Authorization: `Bearer ${token}` },
      signal,
    })
    if (response.status === SAVED) {
      return 'saved'
    }
    if (response.status === 401) {
      return { refused: SIGN_IN_AGAIN }
    }
    return isNoSuchLead(response.status, await response.json())
      ? { refused: NO_LONGER_A_LEAD }
      : 'unavailable'
  } catch {
    return 'unavailable'
  }
}
