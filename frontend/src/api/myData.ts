import { askWithin } from './askWithin.ts'
import { fieldsOf } from './checks.ts'
import type { paths } from './schema.ts'

type DeleteOperation = paths['/me']['delete']

/** The backend's answer when it has not deleted the data, as its OpenAPI description defines it. */
export type NotDeletedBody =
  DeleteOperation['responses'][503]['content']['application/json']

/**
 * What came of asking: the data is deleted; it is not, for the reason the
 * service gives in a sentence without a full stop; or nobody can say, since an
 * answer that was lost may have been either.
 */
export type Deletion = 'deleted' | { notDeleted: string } | 'unavailable' | 'aborted'

// The rows go in one step of the database, which can wait for work of the person's
// that is still being saved, and which the service tries up to three times (TRIES in
// the backend's deletion/removal.py).
export const DELETE_TIMEOUT_MS = 15_000

/**
 * Has the service delete everything it keeps of the signed-in person. Resolves
 * to "deleted" for a 204, which the service also answers when there was nothing
 * to delete; to its own sentence for a 503; to "unavailable" for any other
 * answer, a failed request or no answer within DELETE_TIMEOUT_MS; and to
 * "aborted" for the caller's abort. Never rejects.
 */
export function deleteMyData(token: string, signal?: AbortSignal): Promise<Deletion> {
  return askWithin(DELETE_TIMEOUT_MS, signal, async (requestSignal) => {
    try {
      const response = await fetch('/api/me', {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${token}` },
        signal: requestSignal,
      })
      if (response.status === 204) {
        return 'deleted'
      }
      return response.status === 503 ? refusalIn(await response.json()) : 'unavailable'
    } catch {
      return 'unavailable'
    }
  })
}

function refusalIn(body: unknown): Deletion {
  const detail = fieldsOf<NotDeletedBody>(body)?.detail
  return typeof detail === 'string' ? { notDeleted: detail } : 'unavailable'
}
