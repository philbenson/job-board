import { PROFILE_SECTIONS } from './profile.ts'
import { refusalIn, refusedFor } from './refusals.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
import type { paths } from './schema.ts'

type InterviewRoute = paths['/interview']
type AnswerOperation = paths['/interview/answer']['post']

export type InterviewBody =
  InterviewRoute['get']['responses'][200]['content']['application/json']

/** A line of the conversation, or a section the interviewer saved. */
export type Entry = InterviewBody['entries'][number]

type InterviewStatus = InterviewBody['status']

/** What a start still needs. */
export type MissingItem = InterviewBody['missing'][number]

export type FailureCode = NonNullable<InterviewBody['failure']>

export type SavedSection = Extract<Entry, { kind: 'saved' }>['section']

export type AnswerBody = AnswerOperation['requestBody']['content']['application/json']

export type ConflictBody =
  InterviewRoute['post']['responses'][409]['content']['application/json']

export type AnswerRefusalBody = AnswerOperation['responses'][422]['content']['application/json']

type Got = { interview: InterviewBody }

/** The interview is not in a state for this, as the backend's sentence says. */
type Conflict = { conflict: string }

type NoInterview = 'no interview'

export type InterviewStart = Got | Conflict
export type InterviewAnswer = Got | Conflict | Refused | NoInterview
export type InterviewRetry = Got | Conflict | NoInterview
export type InterviewRemoval = 'deleted' | Conflict | NoInterview

const STATUSES: Record<InterviewStatus, true> = {
  'not-started': true,
  running: true,
  waiting: true,
  failed: true,
  finished: true,
  stopped: true,
}

const MISSING: Record<MissingItem, true> = {
  'working-key': true,
  'checked-resume-text': true,
}

const FAILURES: Record<FailureCode, true> = {
  'timed-out': true,
  'connection-error': true,
  rejected: true,
  'not-permitted': true,
  'model-not-found': true,
  'country-refused': true,
  'billing-or-country': true,
  'no-credit': true,
  'rate-limited': true,
  'server-error': true,
  refused: true,
  'cut-off': true,
  declined: true,
  'empty-reply': true,
  'not-sealed-here': true,
  unopenable: true,
  'key-gone': true,
  interrupted: true,
  unexpected: true,
}

// A section the interviewer could save that the profile does not have fails the type
// check. The other way round, a test of the backend holds the two lists equal.
const SECTIONS: Record<SavedSection, unknown> = PROFILE_SECTIONS

/** For the tests that each has its sentence. */
export const FAILURE_CODES = Object.keys(FAILURES) as FailureCode[]

export function isFailureCode(value: unknown): value is FailureCode {
  return isOneOf(FAILURES, value)
}

/** For the tests that each has its heading. */
export const SAVED_SECTIONS = Object.keys(SECTIONS) as SavedSection[]

const SPOKEN: Record<Exclude<Entry['kind'], 'saved'>, true> = {
  interviewer: true,
  person: true,
  notice: true,
}

/** Before any start the interview is "not-started", never a 404. */
export function fetchInterview(
  getToken: GetToken,
  signal?: AbortSignal,
): Promise<Outcome<Got>> {
  return request({
    getToken,
    path: '/interview',
    signal,
    read: (status, body) => (status === 200 ? gotFrom(body) : null),
  })
}

/**
 * The first turn then runs on the service: no route here waits on the model. A conflict
 * when the interview has already started or a start still needs something.
 */
export function startInterview(
  getToken: GetToken,
  signal?: AbortSignal,
): Promise<Outcome<InterviewStart>> {
  return request<InterviewStart>({
    getToken,
    path: '/interview',
    method: 'POST',
    signal,
    read: (status, body) => {
      if (status === 409) {
        return conflictFrom(body)
      }
      return status === 202 ? gotFrom(body) : null
    },
  })
}

/**
 * Answers the question of `step`, the one the interview named beside it, so it is a
 * conflict when that question was answered since. Comes back as the running interview,
 * with the entries from before the answer, or refused with the first rule the answer
 * broke.
 */
export function answerInterview(
  getToken: GetToken,
  text: string,
  step: string,
  signal?: AbortSignal,
): Promise<Outcome<InterviewAnswer>> {
  return request<InterviewAnswer>({
    getToken,
    path: '/interview/answer',
    method: 'POST',
    json: { text, step } satisfies AnswerBody,
    signal,
    read: (status, body) => {
      if (status === 422) {
        return refusalIn(status, body)
      }
      return status === 202 ? gotFrom(body) : notInAState(status, body)
    },
  })
}

export function retryInterview(
  getToken: GetToken,
  signal?: AbortSignal,
): Promise<Outcome<InterviewRetry>> {
  return request<InterviewRetry>({
    getToken,
    path: '/interview/retry',
    method: 'POST',
    signal,
    read: (status, body) => (status === 202 ? gotFrom(body) : notInAState(status, body)),
  })
}

/**
 * Deletes the conversation and its every step; the profile keeps what the interview
 * saved into it. A conflict while a turn holds it.
 */
export function deleteInterview(
  getToken: GetToken,
  signal?: AbortSignal,
): Promise<Outcome<InterviewRemoval>> {
  return request<InterviewRemoval>({
    getToken,
    path: '/interview',
    method: 'DELETE',
    signal,
    read: (status, body) => (status === 204 ? 'deleted' : notInAState(status, body)),
  })
}

// What the routes that need an interview answer when they do nothing.
function notInAState(status: number, body: unknown): Conflict | NoInterview | null {
  if (status === 404) {
    return 'no interview'
  }
  return status === 409 ? conflictFrom(body) : null
}

function gotFrom(body: unknown): Got | null {
  return isInterview(body) ? { interview: body } : null
}

function conflictFrom(body: unknown): Conflict | null {
  const refusal = refusedFor(body)
  return refusal && { conflict: refusal.refused }
}

function isOneOf<T extends string>(choices: Record<T, unknown>, value: unknown): value is T {
  return typeof value === 'string' && Object.hasOwn(choices, value)
}

/**
 * Whether the body has the interview's shape. A value this page does not know fails it.
 * A read of such a body comes to "page-too-old", and a start, an answer or a retry to
 * "unknown".
 */
function isInterview(body: unknown): body is InterviewBody {
  if (typeof body !== 'object' || body === null) {
    return false
  }
  const {
    status,
    missing,
    failure,
    question,
    step,
    entries,
    model_calls: calls,
    model_call_limit: limit,
  } = body as Partial<Record<keyof InterviewBody, unknown>>
  return (
    isOneOf(STATUSES, status) &&
    Array.isArray(missing) &&
    missing.every((item) => isOneOf(MISSING, item)) &&
    (failure === null || isFailureCode(failure)) &&
    (question === null || typeof question === 'string') &&
    (step === null || typeof step === 'string') &&
    Array.isArray(entries) &&
    entries.every(isEntry) &&
    Number.isInteger(calls) &&
    Number.isInteger(limit)
  )
}

function isEntry(entry: unknown): entry is Entry {
  if (typeof entry !== 'object' || entry === null) {
    return false
  }
  type Field = keyof Extract<Entry, { kind: 'saved' }> | keyof Extract<Entry, { kind: 'person' }>
  const { kind, text, section } = entry as Partial<Record<Field, unknown>>
  return kind === 'saved' ? isOneOf(SECTIONS, section) : isOneOf(SPOKEN, kind) && typeof text === 'string'
}
