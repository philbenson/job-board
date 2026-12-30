import { fieldsOf } from './checks.ts'
import { type GetToken, type Outcome, request } from './request.ts'
import type { paths } from './schema.ts'

type DeleteOperation = paths['/me']['delete']

export type NotDeletedBody =
  DeleteOperation['responses'][503]['content']['application/json']

export type Deletion = 'deleted' | { notDeleted: string }

// The service deletes in one step of the database, which can wait for work of the
// person's that is still being saved, and tries it up to three times (TRIES in the
// backend's deletion/removal.py).
const DELETE_LIMIT_MS = 15_000

/** "deleted" also when there was nothing to delete. */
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
