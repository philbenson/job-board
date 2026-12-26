import { fieldsOf } from './checks.ts'
import { isProviderCode, type ProviderCode } from './modelProviders.ts'
import { refusedFor } from './refusals.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
import type { paths } from './schema.ts'

type ModelKeyRoute = paths['/model-key']

/**
 * A saved key as the backend shows it: provider, last four characters, check
 * time, whether the service can still open it, why the service stopped using it,
 * with when, if it did, and why and when scoring last stopped on it.
 */
export type SavedModelKeyBody =
  ModelKeyRoute['get']['responses'][200]['content']['application/json']

/** The answer to a read when nothing is saved. */
export type NoModelKeyBody =
  ModelKeyRoute['get']['responses'][404]['content']['application/json']

/** A save the backend refused, with a sentence to show the person. */
export type ModelKeyRefusedBody =
  ModelKeyRoute['put']['responses'][409 | 422 | 429 | 503]['content']['application/json']

/**
 * A removal the backend refused, since a key was being checked or the one saved
 * is not the one named.
 */
export type RemovalRefusedBody =
  ModelKeyRoute['delete']['responses'][409]['content']['application/json']

/** What a save sends: the provider and the key itself. */
export type ModelKeyToSaveBody =
  ModelKeyRoute['put']['requestBody']['content']['application/json']

// The answers to a save that hold a sentence for the person: what is wrong with the
// key or the check, or, for a 409, that their data was deleted during the save.
const REFUSAL_STATUSES = new Set([409, 422, 429, 503])

// A save waits on the provider's check, which the backend gives up on after 25
// seconds, so the page waits a little longer than that.
const SAVE_LIMIT_MS = 30_000

// Every reason the service keeps on a key for no longer using it, which a key's
// row is checked against as it is read, and the failure of a run that has ended.
const KEY_FAILURES: Record<NonNullable<SavedModelKeyBody['failure']>, true> = {
  rejected: true,
  'not-permitted': true,
  'no-credit': true,
}

// Every reason the service keeps for a stop of scoring on a key it goes on using.
const SCORING_STOPS: Record<NonNullable<SavedModelKeyBody['scoring_stopped']>, true> = {
  'spend-limit': true,
  'rate-limited': true,
  'billing-or-country': true,
}

/**
 * Whether the service keeps this failure on a key, and so whether a run that
 * ended in it can have had it stop using the key.
 */
export function isKeyFailure(failure: string | null): boolean {
  return failure !== null && Object.hasOwn(KEY_FAILURES, failure)
}

/** The signed-in person's saved key: "none" for the backend's 404. */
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
 * Sends a key to be checked with its provider and saved. The key goes only into
 * this request's body. A 422 for a body the backend could not read at all is a
 * list of problems, which says nothing to a person, and not a refusal.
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
 * checked, and the service refuses when another has been saved since. "removed"
 * also when none was saved.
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
