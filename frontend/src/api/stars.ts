import type { paths } from './schema.ts'

type StarRoute = paths['/stars/{posting_id}']

/** What the route answers when the star is as asked, given or taken away. */
const SAVED: keyof StarRoute['put']['responses'] & keyof StarRoute['delete']['responses'] = 204

const STARS_URL = '/api/stars'

/**
 * Stars one of the person's leads, or takes its star away; "saved" also when
 * it already was so, as after the same change in another tab. After
 * "unavailable" it may have changed all the same. Never rejects; the caller
 * sets the time limit.
 */
export async function starLead(
  token: string,
  postingId: number,
  starred: boolean,
  signal: AbortSignal,
): Promise<'saved' | 'unavailable'> {
  try {
    const response = await fetch(`${STARS_URL}/${postingId}`, {
      method: starred ? 'PUT' : 'DELETE',
      headers: { Authorization: `Bearer ${token}` },
      signal,
    })
    return response.status === SAVED ? 'saved' : 'unavailable'
  } catch {
    return 'unavailable'
  }
}
