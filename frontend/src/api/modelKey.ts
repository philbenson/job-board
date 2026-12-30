import { fieldsOf } from './checks.ts'
import { isProviderCode, type ProviderCode } from './modelProviders.ts'
import { refusedFor } from './refusals.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
import type { paths } from './schema.ts'

type ModelKeyRoute = paths['/model-key']

/** A saved key as the backend shows it: its last four characters, and never the rest. */
export type SavedModelKeyBody =
  ModelKeyRoute['get']['responses'][200]['content']['application/json']

export type NoModelKeyBody =
  ModelKeyRoute['get']['responses'][404]['content']['application/json']

export type ModelKeyRefusedBody =
  ModelKeyRoute['put']['responses'][409 | 422 | 429 | 503]['content']['application/json']

export type RemovalRefusedBody =
  ModelKeyRoute['delete']['responses'][409]['content']['application/json']

export type ModelKeyToSaveBody =
  ModelKeyRoute['put']['requestBody']['content']['application/json']

// The answers to a save that hold a sentence for the person. A 409 says that their data
// was deleted during the save.
const REFUSAL_STATUSES = new Set([409, 422, 429, 503])

// A save waits on the provider's check, which the backend gives up on after 25 seconds.
const SAVE_LIMIT_MS = 30_000

// Every reason the service keeps on a key that it no longer uses.
const KEY_FAILURES: Record<NonNullable<SavedModelKeyBody['failure']>, true> = {
  rejected: true,
  'not-permitted': true,
  'no-credit': true,
}

// Every reason the service keeps for a stop of scoring on a key that it goes on using.
const SCORING_STOPS: Record<NonNullable<SavedModelKeyBody['scoring_stopped']>, true> = {
  'spend-limit': true,
  'rate-limited': true,
  'billing-or-country': true,
}

/** Whether a run that ended in this failure can have had the service stop using the key. */
export function isKeyFailure(failure: string | null): boolean {
  return failure !== null && Object.hasOwn(KEY_FAILURES, failure)
}

export function readModelKey(
  getToken: GetToken,
  signal: AbortSignal,
): Promise<Outcome<{ saved: SavedModelKeyBody } | 'none'>> {
  return request<{ saved: SavedModelKeyBody } | 'none'>({
    getToken,
    path: '/model-key',
    signal,
    read: (status, body) => (status === 404 ? 'none' : savedIn(status, body)),
  })
}

/**
 * The key goes only into this request's body. A 422 for a body the backend could not
 * read at all is a list of problems, which says nothing to a person, and not a refusal.
 */
export function saveModelKey(
  getToken: GetToken,
  provider: ProviderCode,
  key: string,
  signal: AbortSignal,
): Promise<Outcome<{ saved: SavedModelKeyBody } | Refused>> {
  return request<{ saved: SavedModelKeyBody } | Refused>({
    getToken,
    path: '/model-key',
    method: 'PUT',
    json: { provider, key } satisfies ModelKeyToSaveBody,
    signal,
    limitMs: SAVE_LIMIT_MS,
    read: (status, body) =>
      REFUSAL_STATUSES.has(status) ? refusedFor(body) : savedIn(status, body),
  })
}

/**
 * Removes the key the person was shown, and no other: it is named by when it was
 * checked. Refused when another has been saved since, or while one is being checked.
 * "removed" also when none was saved.
 */
export function removeModelKey(
  getToken: GetToken,
  { checked_at }: Pick<SavedModelKeyBody, 'checked_at'>,
  signal: AbortSignal,
): Promise<Outcome<'removed' | Refused>> {
  return request<'removed' | Refused>({
    getToken,
    path: `/model-key?${new URLSearchParams({ checked_at })}`,
    method: 'DELETE',
    signal,
    read: (status, body) => {
      if (status === 409) {
        return refusedFor(body)
      }
      return status === 204 ? 'removed' : null
    },
  })
}

function savedIn(status: number, body: unknown): { saved: SavedModelKeyBody } | null {
  return status === 200 && isSavedKey(body) ? { saved: body } : null
}

function isSavedKey(body: unknown): body is SavedModelKeyBody {
  const fields = fieldsOf<SavedModelKeyBody>(body)
  return (
    fields !== null &&
    isProviderCode(fields.provider) &&
    typeof fields.last_four === 'string' &&
    typeof fields.checked_at === 'string' &&
    !Number.isNaN(Date.parse(fields.checked_at)) &&
    typeof fields.usable === 'boolean' &&
    (fields.failure === null ||
      (typeof fields.failure === 'string' && isKeyFailure(fields.failure))) &&
    isTimeOrNull(fields.failed_at) &&
    (fields.scoring_stopped === null ||
      (typeof fields.scoring_stopped === 'string' &&
        Object.hasOwn(SCORING_STOPS, fields.scoring_stopped))) &&
    isTimeOrNull(fields.scoring_stopped_at)
  )
}

function isTimeOrNull(value: unknown): boolean {
  return value === null || (typeof value === 'string' && !Number.isNaN(Date.parse(value)))
}
