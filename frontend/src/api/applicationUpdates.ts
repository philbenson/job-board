import { type Check, fieldsOf, isDate, isDay, isText, orNull } from './checks.ts'
import { refusalIn } from './refusals.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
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

type NotThereBody =
  paths['/marks/{posting_id}/updates/{update_id}']['delete']['responses'][404]['content']['application/json']

const NO_SUCH_UPDATE = 'no such update'

// What the backend says of what is not there, and not of a route that is not,
// and what the page says of it. Keyed by the backend's own sentences, so another
// wording of one fails the type check here.
const NOT_THERE: Record<NotThereBody['detail'], string> = {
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
 * removal is refused only when the job is no longer marked.
 */
export function changeUpdates(
  getToken: GetToken,
  postingId: number,
  change: UpdateChange,
  signal: AbortSignal,
): Promise<Outcome<UpdateMade | Refused>> {
  const all = `/marks/${postingId}/updates`
  if (change.do === 'remove') {
    return request<UpdateMade | Refused>({
      getToken,
      path: `${all}/${change.id}`,
      method: 'DELETE',
      signal,
      read: (status, body) => {
        const missing = notThere(status, body)
        const gone = missing !== null && missing.refused === NOT_THERE[NO_SUCH_UPDATE]
        return status === 204 || gone ? { removed: change.id } : missing
      },
    })
  }
  const adding = change.do === 'add'
  return request<UpdateMade | Refused>({
    getToken,
    path: adding ? all : `${all}/${change.id}`,
    method: adding ? 'POST' : 'PUT',
    json: change.says,
    signal,
    read: (status, body) => {
      if (status === (adding ? 201 : 200)) {
        return isUpdate(body) ? { update: body } : null
      }
      return notThere(status, body) ?? refusalIn(status, body)
    },
  })
}

/** The refusal of a 404 about an application or an update, or null for any other answer. */
function notThere(status: number, body: unknown): Refused | null {
  const detail = fieldsOf<NotThereBody>(body)?.detail
  return status === 404 && isNotThere(detail) ? { refused: NOT_THERE[detail] } : null
}

function isNotThere(detail: unknown): detail is NotThereBody['detail'] {
  return typeof detail === 'string' && Object.hasOwn(NOT_THERE, detail)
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
