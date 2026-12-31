import { isUpdate } from './applicationUpdates.ts'
import {
  type Check,
  fieldsOf,
  isDate,
  isDay,
  isScore,
  isText,
  isYesOrNo,
  orNull,
} from './checks.ts'
import { isNoSuchLead, NO_LONGER_A_LEAD } from './leadRefused.ts'
import { isLead, LIST_LIMIT_MS } from './leads.ts'
import { forForm, refusalIn, type RefusedForm } from './refusals.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
import type { paths } from './schema.ts'

type MarksRoute = paths['/marks']['get']
type MarkRoute = paths['/marks/{posting_id}']['put']

/** A page of one kind of the person's marks, latest first. */
export type MarksBody = MarksRoute['responses'][200]['content']['application/json']

/** One job the person applied for or passed on, with its lead as it stood then. */
export type Mark = MarksBody['marks'][number]

export type MarkKind = Mark['kind']

export type MarkToMake = MarkRoute['requestBody']['content']['application/json']

export type MarkRefusedBody = MarkRoute['responses'][409]['content']['application/json']

export type MarksPage = { items: Mark[]; total: number }

/** The service's answer to an undo that would lose updates the person was not told of. */
export type UndoRefusedBody = Extract<
  paths['/marks/{posting_id}']['delete']['responses'][409]['content']['application/json'],
  { updates: number }
>

/**
 * `updates` is how many an undo would lose, and `newer` is the kind of the mark that
 * has replaced the one named.
 */
export type MarkUndone =
  | 'undone'
  | (Refused & { updates: number })
  | (Refused & { newer: MarkKind })

type NoSuchMarkBody =
  paths['/marks/{posting_id}']['delete']['responses'][404]['content']['application/json']

// The backend says this of a mark that is not there, and something else of a route that
// is not.
const NO_SUCH_MARK: NoSuchMarkBody['detail'] = 'no such mark'

const KINDS: Record<MarkKind, true> = { applied: true, passed: true }
const MARK_FIELDS: Record<keyof Mark, Check> = {
  posting_id: Number.isInteger,
  kind: isKind,
  reason: orNull(isText),
  marked_at: isDate,
  happened_on: orNull(isDay),
  still_open: isYesOrNo,
  has_brief: isYesOrNo,
  has_resume: isYesOrNo,
  own_fit: orNull(isScore),
  still_weighing: orNull(isText),
  noted: isYesOrNo,
  keeps_documents: isYesOrNo,
  lead: isLead,
  updates: (value) => Array.isArray(value) && value.every(isUpdate),
}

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
 * The job may hold a mark already, made from another board's posting, and that mark is
 * then the answer. A mark that is refused because the job holds one of the other kind
 * says which in `other`.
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
