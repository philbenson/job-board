import { fieldsOf } from './checks.ts'
import { isProviderCode, type ProviderCode } from './modelProviders.ts'
import type { paths } from './schema.ts'

type ModelKeyRoute = paths['/model-key']

/**
 * A saved key as the backend shows it: provider, last four characters, check
 * time, whether the service can still open it, and why scoring stopped using
 * it, with when, if it did.
 */
export type SavedModelKeyBody =
  ModelKeyRoute['get']['responses'][200]['content']['application/json']

/** The answer to a read when nothing is saved. */
export type NoModelKeyBody =
  ModelKeyRoute['get']['responses'][404]['content']['application/json']

/** What a save sends: the provider and the key itself. */
export type ModelKeyToSaveBody =
  ModelKeyRoute['put']['requestBody']['content']['application/json']

// The answers to a save that hold a sentence for the person: what is wrong with the
// key or the check, or, for a 409, that their data was deleted during the save.
const REFUSAL_STATUSES = [409, 422, 429, 503] as const

type RefusalStatus = (typeof REFUSAL_STATUSES)[number]

/** A save the backend refused, with a sentence to show the person. */
export type ModelKeyRefusedBody =
  ModelKeyRoute['put']['responses'][RefusalStatus]['content']['application/json']

export type ModelKeyRead = { saved: SavedModelKeyBody } | 'none' | 'unavailable'

export type ModelKeySave =
  | { saved: SavedModelKeyBody }
  | { refused: string }
  | 'unavailable'

export type ModelKeyRemoval = 'removed' | 'unavailable'

const MODEL_KEY_URL = '/api/model-key'
// Every reason the service keeps on a key for no longer using it, which a key's
// row is checked against as it is read, and the failure of a run that has ended.
const KEY_FAILURES: Record<NonNullable<SavedModelKeyBody['failure']>, true> = {
  rejected: true,
  'not-permitted': true,
  'no-credit': true,
}

/**
 * Whether the service keeps this failure on a key, and so whether a run that
 * ended in it can have had it stop using the key.
 */
export function isKeyFailure(failure: string | null): boolean {
  return failure !== null && Object.hasOwn(KEY_FAILURES, failure)
}

/**
 * The signed-in person's saved key: "none" for the backend's 404, and
 * "unavailable" for any other answer, a body outside the contract, or a
 * failed request. Never rejects; the caller sets the time limit.
 */
export async function readModelKey(
  token: string,
  signal: AbortSignal,
): Promise<ModelKeyRead> {
  try {
    const response = await fetch(MODEL_KEY_URL, {
      headers: { Authorization: `Bearer ${token}` },
      signal,
    })
    if (response.status === 404) {
      return 'none'
    }
    if (response.status !== 200) {
      return 'unavailable'
    }
    const body: unknown = await response.json()
    return isSavedKey(body) ? { saved: body } : 'unavailable'
  } catch {
    return 'unavailable'
  }
}

/**
 * Sends a key to be checked with its provider and saved. The backend's 409, 422,
 * 429 and 503 refusals come back with their sentence; any other answer, a body
 * outside the contract, or a failed request is "unavailable". The key goes only
 * into this request's body. Never rejects; the caller sets the time limit.
 */
export async function saveModelKey(
  token: string,
  provider: ProviderCode,
  key: string,
  signal: AbortSignal,
): Promise<ModelKeySave> {
  const toSave = { provider, key } satisfies ModelKeyToSaveBody
  try {
    const response = await fetch(MODEL_KEY_URL, {
      method: 'PUT',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(toSave),
      signal,
    })
    const body: unknown = await response.json()
    if (response.status === 200) {
      return isSavedKey(body) ? { saved: body } : 'unavailable'
    }
    if (REFUSAL_STATUSES.some((status) => status === response.status)) {
      // A 422 for a body the backend could not read at all is a list of
      // problems, not a refusal with a sentence, and reads as no answer.
      return isRefusal(body) ? { refused: body.detail } : 'unavailable'
    }
    return 'unavailable'
  } catch {
    return 'unavailable'
  }
}

/**
 * Removes the signed-in person's key; "removed" also when none was saved.
 * Never rejects; the caller sets the time limit.
 */
export async function removeModelKey(
  token: string,
  signal: AbortSignal,
): Promise<ModelKeyRemoval> {
  try {
    const response = await fetch(MODEL_KEY_URL, {
      method: 'DELETE',
      headers: { Authorization: `Bearer ${token}` },
      signal,
    })
    return response.status === 204 ? 'removed' : 'unavailable'
  } catch {
    return 'unavailable'
  }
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
    (fields.failed_at === null ||
      (typeof fields.failed_at === 'string' && !Number.isNaN(Date.parse(fields.failed_at))))
  )
}

function isRefusal(body: unknown): body is ModelKeyRefusedBody {
  const fields = fieldsOf<ModelKeyRefusedBody>(body)
  return fields !== null && typeof fields.detail === 'string'
}
