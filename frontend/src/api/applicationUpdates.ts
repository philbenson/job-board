import { type Check, fieldsOf, isDate, isDay, isText, orNull } from './checks.ts'
import { refusedSentence } from './refusedSentence.ts'
import type { paths } from './schema.ts'

type AddRoute = paths['/marks/{posting_id}/updates']['post']

/** One thing that happened after the person applied for a job, on its day. */
export type Update = AddRoute['responses'][201]['content']['application/json']

/** What an update says: its day, its stage, and a note if there is one. */
export type UpdateToWrite = AddRoute['requestBody']['content']['application/json']

/** A change of the updates on one application. */
export type UpdateChange =
  | { do: 'add'; says: UpdateToWrite }
  | { do: 'correct'; id: number; says: UpdateToWrite }
  | { do: 'remove'; id: number }

/** A change the service made: the update as it keeps it, or the one that has gone. */
export type UpdateMade = { update: Update } | { removed: number }

/** How far an application had come, as the service names it. */
export type Stage = Update['stage']

/** Each stage in the words the page says it in, in the order a hiring process runs. */
export const STAGE_NAMES: Record<Stage, string> = {
  'heard-back': 'Heard back',
  'recruiter-screen': 'Recruiter screen',
  interview: 'Interview',
  'final-round': 'Final round',
  offer: 'Offer',
  rejected: 'Rejected',
  withdrew: 'Withdrew',
  'no-response': 'No response',
}

/** Whether `value` is a stage the page has words for. */
export function isStage(value: unknown): value is Stage {
  return typeof value === 'string' && Object.hasOwn(STAGE_NAMES, value)
}

/** The backend's longest note, MAX_NOTE_LENGTH in marks/updates.py. */
export const MAX_NOTE_LENGTH = 500

const NO_SUCH_UPDATE = 'no such update'

// What the backend says of what is not there, and not of a route that is not,
// and what the page says of it.
const NOT_THERE: Record<string, string> = {
  'no such mark': 'This job is no longer marked as one you applied to.',
  [NO_SUCH_UPDATE]: 'This update is no longer there. It was removed somewhere else.',
}

// Keyed by the body's own names, so one the backend adds or renames fails the
// type check here until it is listed.
const UPDATE_FIELDS: Record<keyof Update, Check> = {
  id: Number.isInteger,
  happened_on: isDay,
  stage: isStage,
  note: orNull(isText),
  written_at: isDate,
}

/**
 * Adds, corrects or removes one update on the application for a posting. One
 * already gone counts as removed, as after a removal in another tab, so a
 * removal is refused only when the job is no longer marked. A refusal comes
 * back with a sentence to show; anything else is "unavailable". Never rejects;
 * the caller sets the time limit.
 */
export async function changeUpdates(
  token: string,
  postingId: number,
  change: UpdateChange,
  signal: AbortSignal,
): Promise<UpdateMade | { refused: string } | 'unavailable'> {
  const all = `/api/marks/${postingId}/updates`
  const authorization = { Authorization: `Bearer ${token}` }
  try {
    if (change.do === 'remove') {
      const response = await fetch(`${all}/${change.id}`, {
        method: 'DELETE',
        headers: authorization,
        signal,
      })
      if (response.status === 204) {
        return { removed: change.id }
      }
      const body: unknown = await response.json()
      const missing = response.status === 404 ? notThere(body) : null
      if (missing === NOT_THERE[NO_SUCH_UPDATE]) {
        return { removed: change.id }
      }
      return missing === null ? 'unavailable' : { refused: missing }
    }
    const adding = change.do === 'add'
    const response = await fetch(adding ? all : `${all}/${change.id}`, {
      method: adding ? 'POST' : 'PUT',
      headers: { ...authorization, 'Content-Type': 'application/json' },
      body: JSON.stringify(change.says),
      signal,
    })
    const body: unknown = await response.json()
    if (response.ok) {
      return isUpdate(body) ? { update: body } : 'unavailable'
    }
    const refused =
      response.status === 404 ? notThere(body) : refusedSentence(response.status, body)
    return refused === null ? 'unavailable' : { refused }
  } catch {
    return 'unavailable'
  }
}

/** The sentence for a 404 about an application or an update, or null for any other. */
function notThere(body: unknown): string | null {
  const detail = fieldsOf<{ detail: string }>(body)?.detail
  return typeof detail === 'string' && Object.hasOwn(NOT_THERE, detail)
    ? (NOT_THERE[detail] ?? null)
    : null
}

/** An application's updates once a change is made, in the order the service lists them. */
export function updatesAfter(updates: readonly Update[], made: UpdateMade): Update[] {
  const changed = 'update' in made ? made.update.id : made.removed
  const others = updates.filter((update) => update.id !== changed)
  return 'update' in made ? [...others, made.update].sort(latestFirst) : others
}

/** The service's order: the latest day first, then the one written last, then the highest number. */
export function latestFirst(one: Update, other: Update): number {
  if (one.happened_on !== other.happened_on) {
    return one.happened_on < other.happened_on ? 1 : -1
  }
  return Date.parse(other.written_at) - Date.parse(one.written_at) || other.id - one.id
}

export function isUpdate(body: unknown): body is Update {
  const fields = fieldsOf<Update>(body)
  return (
    fields !== null &&
    Object.entries(UPDATE_FIELDS).every(([name, check]) => check(fields[name as keyof Update]))
  )
}
