import { isUpdate } from './applicationUpdates.ts'
import { type Check, fieldsOf, isDate, isText, isYesOrNo, orNull } from './checks.ts'
import { isNoSuchLead, NO_LONGER_A_LEAD, SIGN_IN_AGAIN } from './leadRefused.ts'
import { isLead } from './leads.ts'
import { refusedSentence } from './refusedSentence.ts'
import type { paths } from './schema.ts'

type MarksRoute = paths['/marks']['get']
type MarkRoute = paths['/marks/{posting_id}']['put']

/** The marks route's body: a page of one kind of the person's marks, newest first. */
export type MarksBody = MarksRoute['responses'][200]['content']['application/json']

/** One job the person applied for or passed on, with its lead as it stood then. */
export type Mark = MarksBody['marks'][number]

/** What a person did about a job: applied for it, or passed on it. */
export type MarkKind = Mark['kind']

/** What a mark sends: its kind, and for a pass the reason, if they gave one. */
export type MarkToMake = MarkRoute['requestBody']['content']['application/json']

/** A mark the backend refused, with a sentence to show the person. */
export type MarkRefusedBody = MarkRoute['responses'][409]['content']['application/json']

/** Some of the person's marks of one kind, and how many of that kind they have in all. */
export type MarksPage = { items: Mark[]; total: number }

/** The service's answer to an undo that would lose updates the person was not told of. */
export type UndoRefusedBody = Extract<
  paths['/marks/{posting_id}']['delete']['responses'][409]['content']['application/json'],
  { updates: number }
>

export type MarkMade = { mark: Mark } | { refused: string } | 'unavailable'

/** An undo refused for the updates it would lose also says how many those are. */
export type MarkUndone =
  | 'undone'
  | { refused: string; updates: number }
  | { refused: string }
  | 'unavailable'

/** The backend's longest reason, MAX_REASON_LENGTH in marks/routes.py. */
export const MAX_REASON_LENGTH = 200

const MARKS_URL = '/api/marks'
// What the backend says of a mark that is not there, and not of a route that is not.
const NO_SUCH_MARK = 'no such mark'

// Keyed by the body's own names, so one the backend adds or renames fails the
// type check here until it is listed; one check per field, the same way.
const KINDS: Record<MarkKind, true> = { applied: true, passed: true }
const MARK_FIELDS: Record<keyof Mark, Check> = {
  posting_id: Number.isInteger,
  kind: (value) => typeof value === 'string' && Object.hasOwn(KINDS, value),
  reason: orNull(isText),
  marked_at: isDate,
  listed: isYesOrNo,
  has_brief: isYesOrNo,
  has_resume: isYesOrNo,
  lead: isLead,
  updates: (value) => Array.isArray(value) && value.every(isUpdate),
}

/**
 * The signed-in person's marks of one kind, newest first, from the
 * `offset`-th on. "unavailable" for any answer but a 200 with a body inside
 * the contract, and for a failed request. Never rejects; the caller sets the
 * time limit.
 */
export async function readMarks(
  token: string,
  kind: MarkKind,
  offset: number,
  signal: AbortSignal,
): Promise<MarksPage | 'unavailable'> {
  try {
    const response = await fetch(`${MARKS_URL}?kind=${kind}&offset=${offset}`, {
      headers: { Authorization: `Bearer ${token}` },
      signal,
    })
    if (response.status !== 200) {
      return 'unavailable'
    }
    const body = fieldsOf<MarksBody>(await response.json())
    const marks = body?.marks
    const total = body?.total
    return Array.isArray(marks) && marks.every(isMark) && Number.isInteger(total)
      ? { items: marks, total: total as number }
      : 'unavailable'
  } catch {
    return 'unavailable'
  }
}

/**
 * Marks a lead as applied for or passed on. The job may hold a mark already,
 * made from another board's posting, and that mark is then the answer. A
 * refusal comes back with its sentence; anything else is "unavailable", and the
 * mark may have been made all the same. Never rejects; the caller sets the
 * time limit.
 */
export async function markLead(
  token: string,
  postingId: number,
  toMake: MarkToMake,
  signal: AbortSignal,
): Promise<MarkMade> {
  try {
    const response = await fetch(`${MARKS_URL}/${postingId}`, {
      method: 'PUT',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(toMake),
      signal,
    })
    if (response.status === 401) {
      return { refused: SIGN_IN_AGAIN }
    }
    const body: unknown = await response.json()
    if (response.status === 200) {
      return isMark(body) ? { mark: body } : 'unavailable'
    }
    if (isNoSuchLead(response.status, body)) {
      return { refused: NO_LONGER_A_LEAD }
    }
    const refused = refusedSentence(response.status, body)
    return refused === null ? 'unavailable' : { refused }
  } catch {
    return 'unavailable'
  }
}

/**
 * Takes back one of the person's marks; "undone" also when it had already
 * gone, as after an undo in another tab. `losing` is how many updates the
 * person was told would go with it: the service refuses to lose more, but does
 * not notice one swapped for another since. After "unavailable" the mark may
 * have gone all the same. Never rejects; the caller sets the time limit.
 */
export async function undoMark(
  token: string,
  postingId: number,
  signal: AbortSignal,
  losing = 0,
): Promise<MarkUndone> {
  try {
    const told = losing > 0 ? `?losing=${losing}` : ''
    const response = await fetch(`${MARKS_URL}/${postingId}${told}`, {
      method: 'DELETE',
      headers: { Authorization: `Bearer ${token}` },
      signal,
    })
    if (response.status === 204) {
      return 'undone'
    }
    if (response.status === 401) {
      return { refused: SIGN_IN_AGAIN }
    }
    const body: unknown = await response.json()
    if (response.status === 409) {
      const refusal = fieldsOf<UndoRefusedBody>(body)
      return typeof refusal?.detail === 'string' && Number.isInteger(refusal.updates)
        ? { refused: refusal.detail, updates: Number(refusal.updates) }
        : 'unavailable'
    }
    const gone = response.status === 404 && fieldsOf<{ detail: string }>(body)?.detail === NO_SUCH_MARK
    return gone ? 'undone' : 'unavailable'
  } catch {
    return 'unavailable'
  }
}

export function isMark(body: unknown): body is Mark {
  const fields = fieldsOf<Mark>(body)
  return (
    fields !== null &&
    Object.entries(MARK_FIELDS).every(([name, check]) => check(fields[name as keyof Mark]))
  )
}
