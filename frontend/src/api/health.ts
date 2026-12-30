import { fieldsOf } from './checks.ts'
import { type Outcome, request } from './request.ts'
import type { paths } from './schema.ts'

export type HealthBody =
  paths['/health']['get']['responses'][200]['content']['application/json']

const OK_STATUS = 'ok' satisfies HealthBody['status']

export function fetchHealth(signal?: AbortSignal): Promise<Outcome<'ok'>> {
  return request({
    getToken: null,
    path: '/health',
    signal,
    read: (status, body) =>
      status === 200 && fieldsOf<HealthBody>(body)?.status === OK_STATUS ? 'ok' : null,
  })
}
