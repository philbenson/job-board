import { isUpdate } from './applicationUpdates.ts'
import { type Check, fieldsOf, isDate, isText, isYesOrNo, orNull } from './checks.ts'
import { isNoSuchLead, NO_LONGER_A_LEAD } from './leadRefused.ts'
import { isLead, LIST_LIMIT_MS } from './leads.ts'
import { refusalIn } from './refusals.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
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

/** An undo refused for the updates it would lose also says how many those are. */
export type MarkUndone = 'undone' | (Refused & { updates: number }) | Refused

/** The backend's longest reason, MAX_REASON_LENGTH in marks/routes.py. */
export const MAX_REASON_LENGTH = 200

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
 * `offset`-th on.
 */
export function readMarks(
  getToken: GetToken,
  kind: MarkKind,
  offset: number,
  signal: AbortSignal,
): Promise<Outcome<MarksPage>> {
  return request({
    getToken,
    path: `/marks?kind=${kind}&offset=${offset}`,
    signal,
    limitMs: LIST_LIMIT_MS,
    read: (status, body) => (status === 200 ? pageIn(body) : null),
  })
}

/**
 * Marks a lead as applied for or passed on. The job may hold a mark already,
 * made from another board's posting, and that mark is then the answer.
 */
export function markLead(
  getToken: GetToken,
  postingId: number,
  toMake: MarkToMake,
  signal: AbortSignal,
): Promise<Outcome<{ mark: Mark } | Refused>> {
  return request({
    getToken,
    path: `/marks/${postingId}`,
    method: 'PUT',
    json: toMake,
    signal,
    read: (status, body) => {
      if (status === 200) {
        return isMark(body) ? { mark: body } : null
      }
      return isNoSuchLead(status, body)
        ? { refused: NO_LONGER_A_LEAD }
        : refusalIn(status, body)
    },
  })
}

/**
 * Takes back one of the person's marks; "undone" also when it had already
 * gone, as after an undo in another tab. `losing` is how many updates the
 * person was told would go with it: the service refuses to lose more, but does
 * not notice one swapped for another since.
 */
export function undoMark(
  getToken: GetToken,
  postingId: number,
  signal: AbortSignal,
  losing = 0,
): Promise<Outcome<MarkUndone>> {
  const told = losing > 0 ? `?losing=${losing}` : ''
  return request<MarkUndone>({
    getToken,
    path: `/marks/${postingId}${told}`,
    method: 'DELETE',
    signal,
    read: (status, body) => {
      if (status === 409) {
        const refusal = fieldsOf<UndoRefusedBody>(body)
        return typeof refusal?.detail === 'string' && Number.isInteger(refusal.updates)
          ? { refused: refusal.detail, updates: Number(refusal.updates) }
          : null
      }
      const gone =
        status === 404 && fieldsOf<{ detail: string }>(body)?.detail === NO_SUCH_MARK
      return status === 204 || gone ? 'undone' : null
    },
  })
}

function pageIn(body: unknown): MarksPage | null {
  const fields = fieldsOf<MarksBody>(body)
  const marks = fields?.marks
  const total = fields?.total
  return Array.isArray(marks) && marks.every(isMark) && Number.isInteger(total)
    ? { items: marks, total: total as number }
    : null
}

export function isMark(body: unknown): body is Mark {
  const fields = fieldsOf<Mark>(body)
  return (
    fields !== null &&
    Object.entries(MARK_FIELDS).every(([name, check]) => check(fields[name as keyof Mark]))
  )
}
