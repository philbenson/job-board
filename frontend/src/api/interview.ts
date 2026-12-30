import { PROFILE_SECTIONS } from './profile.ts'
import { refusalIn, refusedFor } from './refusals.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
import type { paths } from './schema.ts'

type InterviewRoute = paths['/interview']
type AnswerOperation = paths['/interview/answer']['post']

/** The signed-in person's interview, as the backend's OpenAPI description defines it. */
export type InterviewBody =
  InterviewRoute['get']['responses'][200]['content']['application/json']

/** One line of the conversation, or a section the interviewer saved. */
export type Entry = InterviewBody['entries'][number]

type InterviewStatus = InterviewBody['status']

/** What a start still needs. */
export type MissingItem = InterviewBody['missing'][number]

/** Why the interviewer's last turn failed, as the backend names it. */
export type FailureCode = NonNullable<InterviewBody['failure']>

/** A profile section the interviewer can save. */
export type SavedSection = Extract<Entry, { kind: 'saved' }>['section']

/** The body that answers the question the interview waits on. */
export type AnswerBody = AnswerOperation['requestBody']['content']['application/json']

/** The backend's refusal of a step the interview is not in a state to take. */
export type ConflictBody =
  InterviewRoute['post']['responses'][409]['content']['application/json']

/** The backend's refusal of an answer that breaks one of its rules. */
export type AnswerRefusalBody = AnswerOperation['responses'][422]['content']['application/json']

/** The interview as the backend answered it. */
type Got = { interview: InterviewBody }

/** The backend's 409: the interview is not in a state for this, with its sentence. */
type Conflict = { conflict: string }

/** The backend's 404: the person has no interview to answer, retry or delete. */
type NoInterview = 'no interview'

export type InterviewStart = Got | Conflict
export type InterviewAnswer = Got | Conflict | Refused | NoInterview
export type InterviewRetry = Got | Conflict | NoInterview
export type InterviewRemoval = 'deleted' | Conflict | NoInterview

// The values the backend sends for each closed set, keyed by the generated
// union, so a value the backend adds fails the type check until it is here.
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

// The interviewer saves the profile's own sections. One it could save that the
// profile does not have fails the type check. The other way round, a test of
// the backend holds the two lists equal.
const SECTIONS: Record<SavedSection, unknown> = PROFILE_SECTIONS

/** Every failure code the backend sends, for a check that each has its sentence. */
export const FAILURE_CODES = Object.keys(FAILURES) as FailureCode[]

/** Whether a value is one of them, for whatever else fails as a turn does. */
export function isFailureCode(value: unknown): value is FailureCode {
  return isOneOf(FAILURES, value)
}

/** Every section the interviewer can save, for a check that each has its heading. */
export const SAVED_SECTIONS = Object.keys(SECTIONS) as SavedSection[]

const SPOKEN: Record<Exclude<Entry['kind'], 'saved'>, true> = {
  interviewer: true,
  person: true,
  notice: true,
}

/**
 * Reads the signed-in person's interview: "not-started" before any start,
 * never a 404.
 */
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
 * Starts the interview, whose first turn then runs on the service: no route
 * here waits on the model. A conflict when it has already started or a start
 * still needs something.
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
 * Sends `text` as the answer to the question of `step`, the one the interview
 * named beside it, so it is a conflict when that question was answered since.
 * Comes back as the running interview, holding the entries from before the
 * answer, or refused with the first rule the answer broke.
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

/** Runs a failed interview's turn again. */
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
 * Deletes the conversation and every step the interviewer saved of it; the
 * profile keeps what the interview saved into it. A conflict while a turn
 * holds it.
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

// The answers the answer, retry and delete routes give alike when they do nothing.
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

// One of the record's own keys, never one every object inherits.
function isOneOf<T extends string>(choices: Record<T, unknown>, value: unknown): value is T {
  return typeof value === 'string' && Object.hasOwn(choices, value)
}

/**
 * Whether the body has the interview's shape. A status, failure code or
 * section this page does not know means it is older than the backend, and
 * only a reload brings the newer, so the body reads as "page-too-old".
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
