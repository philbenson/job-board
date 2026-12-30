import { fieldsOf } from './checks.ts'
import { type GetToken, type Outcome, request } from './request.ts'
import type { paths } from './schema.ts'

export type MeBody =
  paths['/me']['get']['responses'][200]['content']['application/json']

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
