import { fieldsOf } from './checks.ts'
import { type GetToken, type Outcome, request } from './request.ts'
import type { paths } from './schema.ts'

/** The me route's body, as the backend's OpenAPI description defines it. */
export type MeBody =
  paths['/me']['get']['responses'][200]['content']['application/json']

/**
 * Asks the backend who the session token is for: "recognised" only when it
 * answers with the person's whole-number id.
 */
export function fetchMe(
  getToken: GetToken,
  signal?: AbortSignal,
): Promise<Outcome<'recognised'>> {
  return request({
    getToken,
    path: '/me',
    signal,
    read: (status, body) =>
      status === 200 && Number.isInteger(fieldsOf<MeBody>(body)?.id) ? 'recognised' : null,
  })
}
