import { isUpdate } from './applicationUpdates.ts'
import { type Check, fieldsOf, isDate, isText, isYesOrNo, orNull } from './checks.ts'
import { isNoSuchLead, NO_LONGER_A_LEAD } from './leadRefused.ts'
import { isLead, LIST_LIMIT_MS } from './leads.ts'
import { forForm, refusalIn, type RefusedForm } from './refusals.ts'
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

/**
 * An undo refused for the updates it would lose also says how many those are,
 * and one refused as another mark has replaced the one named says its kind.
 */
export type MarkUndone =
  | 'undone'
  | (Refused & { updates: number })
  | (Refused & { newer: MarkKind })

type NoSuchMarkBody =
  paths['/marks/{posting_id}']['delete']['responses'][404]['content']['application/json']

// What the backend says of a mark that is not there, and not of a route that is not.
// Its type is the backend's own sentence, so another wording fails the type check here.
const NO_SUCH_MARK: NoSuchMarkBody['detail'] = 'no such mark'

// Keyed by the body's own names, so one the backend adds or renames fails the
// type check here until it is listed; one check per field, the same way.
const KINDS: Record<MarkKind, true> = { applied: true, passed: true }
const MARK_FIELDS: Record<keyof Mark, Check> = {
  posting_id: Number.isInteger,
  kind: isKind,
  reason: orNull(isText),
  marked_at: isDate,
  still_open: isYesOrNo,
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
 * made from another board's posting, and that mark is then the answer. A mark
 * refused as the job holds one of the other kind says which in `other`.
 */
export function markLead(
  getToken: GetToken,
  postingId: number,
  toMake: MarkToMake,
  signal: AbortSignal,
): Promise<Outcome<{ mark: Mark } | RefusedForm | (Refused & { other: MarkKind })>> {
  return request<{ mark: Mark } | RefusedForm | (Refused & { other: MarkKind })>({
    getToken,
    path: `/marks/${postingId}`,
    method: 'PUT',
    json: toMake,
    signal,
    read: (status, body) => {
      if (status === 200) {
        return isMark(body) ? { mark: body } : null
      }
      const other = fieldsOf<MarkRefusedBody>(body)?.marked
      const refusal = refusalIn(status, body)
      if (status === 409 && refusal !== null && isKind(other)) {
        return { ...refusal, other }
      }
      return isNoSuchLead(status, body)
        ? { refused: NO_LONGER_A_LEAD }
        : forForm(status, refusal)
    },
  })
}

/**
 * Takes back the mark the person was shown, and no other: it is named by when it
 * was made, and the service refuses the undo when another has replaced it since.
 * "undone" also when it had already gone, as after an undo in another tab.
 * `losing` is how many updates the person was told would go with it: the service
 * refuses to lose more, but does not notice one swapped for another since.
 */
export function undoMark(
  getToken: GetToken,
  { posting_id, marked_at }: Pick<Mark, 'posting_id' | 'marked_at'>,
  signal: AbortSignal,
  losing = 0,
): Promise<Outcome<MarkUndone>> {
  const named = new URLSearchParams({ marked_at })
  if (losing > 0) {
    named.set('losing', String(losing))
  }
  return request<MarkUndone>({
    getToken,
    path: `/marks/${posting_id}?${named}`,
    method: 'DELETE',
    signal,
    read: (status, body) => {
      if (status === 409) {
        return undoRefusal(body)
      }
      const gone =
        status === 404 && fieldsOf<NoSuchMarkBody>(body)?.detail === NO_SUCH_MARK
      return status === 204 || gone ? 'undone' : null
    },
  })
}

function undoRefusal(body: unknown): MarkUndone | null {
  const refusal = fieldsOf<UndoRefusedBody & MarkRefusedBody>(body)
  if (typeof refusal?.detail !== 'string') {
    return null
  }
  if (isKind(refusal.marked)) {
    return { refused: refusal.detail, newer: refusal.marked }
  }
  return Number.isInteger(refusal.updates)
    ? { refused: refusal.detail, updates: Number(refusal.updates) }
    : null
}

// Its own names only, never one every object inherits.
function isKind(value: unknown): value is MarkKind {
  return typeof value === 'string' && Object.hasOwn(KINDS, value)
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
