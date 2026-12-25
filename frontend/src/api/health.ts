import { fieldsOf } from './checks.ts'
import { type Outcome, request } from './request.ts'
import type { paths } from './schema.ts'

/** The health route's body, as the backend's OpenAPI description defines it. */
export type HealthBody =
  paths['/health']['get']['responses'][200]['content']['application/json']

// Checked against the body, so renaming the value in the backend fails the
// type check here instead of showing a healthy service as unavailable.
const OK_STATUS = 'ok' satisfies HealthBody['status']

/**
 * Asks the backend whether it is up, which needs no sign-in: "ok" only when the
 * service says so itself.
 */
export function fetchHealth(signal?: AbortSignal): Promise<Outcome<'ok'>> {
  return request({
    getToken: null,
    path: '/health',
    signal,
    read: (status, body) =>
      status === 200 && fieldsOf<HealthBody>(body)?.status === OK_STATUS ? 'ok' : null,
  })
}
