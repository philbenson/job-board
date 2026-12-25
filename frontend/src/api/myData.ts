import { fieldsOf } from './checks.ts'
import { type GetToken, type Outcome, request } from './request.ts'
import type { paths } from './schema.ts'

type DeleteOperation = paths['/me']['delete']

/** The backend's answer when it has not deleted the data, as its OpenAPI description defines it. */
export type NotDeletedBody =
  DeleteOperation['responses'][503]['content']['application/json']

/**
 * What came of asking: the data is deleted, or it is not, for the reason the
 * service gives in a sentence without a full stop.
 */
export type Deletion = 'deleted' | { notDeleted: string }

// The rows go in one step of the database, which can wait for work of the person's
// that is still being saved, and which the service tries up to three times (TRIES in
// the backend's deletion/removal.py).
const DELETE_LIMIT_MS = 15_000

/**
 * Has the service delete everything it keeps of the signed-in person;
 * "deleted" also when there was nothing to delete.
 */
export function deleteMyData(
  getToken: GetToken,
  signal?: AbortSignal,
): Promise<Outcome<Deletion>> {
  return request<Deletion>({
    getToken,
    path: '/me',
    method: 'DELETE',
    signal,
    limitMs: DELETE_LIMIT_MS,
    read: (status, body) => {
      if (status === 204) {
        return 'deleted'
      }
      const detail = status === 503 ? fieldsOf<NotDeletedBody>(body)?.detail : null
      return typeof detail === 'string' ? { notDeleted: detail } : null
    },
  })
}
