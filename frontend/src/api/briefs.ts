import { askWithin } from './askWithin.ts'
import { type Check, isDate, isText, isYesOrNo, orNull, passes, wholeFrom } from './checks.ts'
import { isFailureCode } from './interview.ts'
import { isNoSuchLead } from './leadRefused.ts'
import { refusedSentence } from './refusedSentence.ts'
import type { paths } from './schema.ts'

type BriefRoute = paths['/leads/{posting_id}/brief']

/** The person's brief about a job as it stands, and how many more they may ask for. */
export type BriefOfJob = BriefRoute['get']['responses'][200]['content']['application/json']

/** What a model wrote about a job, kept until the next about it is written. */
export type WrittenBrief = NonNullable<BriefOfJob['brief']>

type Got = { kind: 'brief'; of: BriefOfJob }

/** What throwing a brief away came to; refused, a newer one stands in its place. */
export type ThrownAway = 'thrown-away' | Refused | Failure

/** The service did not do as it was asked, with the sentence to show for it. */
type Refused = { kind: 'refused'; message: string }

type Failure = 'unavailable' | 'aborted'

export type BriefRead = Got | Refused | Failure

/** What the route answers when there is no brief any more, whether or not there was. */
const THROWN_AWAY: keyof BriefRoute['delete']['responses'] = 204

// Each route reads or writes a few rows and starts at most a task, never
// waiting on the model, so a reply slower than this is no reply at all.
export const BRIEF_TIMEOUT_MS = 5_000

const NOT_RATED = 'This job is no longer among those rated for you.'

const isCount = wholeFrom(0, Number.MAX_SAFE_INTEGER)
const isNumber = wholeFrom(1, Number.MAX_SAFE_INTEGER)

const listOf =
  (check: Check): Check =>
  (value) =>
    Array.isArray(value) && value.every(check)

const FIT_FIELDS: Record<keyof WrittenBrief['fits'][number], Check> = {
  asked: isText,
  have: isText,
  words: isText,
  found_in: (value) => value === 'resume' || value === 'profile',
}

const GAP_FIELDS: Record<keyof WrittenBrief['gaps'][number], Check> = {
  asked: isText,
  say: isText,
}

const WRITTEN_FIELDS: Record<keyof WrittenBrief, Check> = {
  id: isNumber,
  job: listOf(isText),
  fits: listOf((value) => passes(value, FIT_FIELDS)),
  gaps: listOf((value) => passes(value, GAP_FIELDS)),
  questions: listOf(isText),
  not_said: listOf(isText),
  dropped: isCount,
  posting_read_at: isDate,
  changed: isYesOrNo,
}

const BRIEF_FIELDS: Record<keyof BriefOfJob, Check> = {
  brief: orNull((value) => passes(value, WRITTEN_FIELDS)),
  running: isYesOrNo,
  last_asked: orNull(isNumber),
  // One this page does not know means it is older than the service, and only a
  // reload brings the newer, so the whole body reads as no answer.
  failure: orNull(isFailureCode),
  left: isCount,
  a_day: isCount,
  next_at: orNull(isDate),
}

/**
 * Reads the signed-in person's brief about a job. Resolves to it only for a 200
 * of the contract's shape; to the sentence to show when the job is not rated for
 * them; to "unavailable" for any other answer, a failed request or no answer
 * within BRIEF_TIMEOUT_MS; and to "aborted" for the caller's abort. Never
 * rejects.
 */
export function fetchBrief(
  token: string,
  postingId: number,
  signal?: AbortSignal,
): Promise<BriefRead> {
  return ask(token, postingId, 'GET', signal)
}

/**
 * Has a brief about a job written. Resolves to it as being written for a 202; to
 * the sentence to show when the service will not; and like fetchBrief otherwise.
 * After "unavailable" it may be being written all the same. Never rejects.
 */
export function writeBrief(
  token: string,
  postingId: number,
  signal?: AbortSignal,
): Promise<BriefRead> {
  return ask(token, postingId, 'POST', signal)
}

/**
 * Throws away the brief about a job that `briefId` names, which is safe to ask
 * for twice. Resolves to the sentence to show when a newer one stands, which is
 * left as it is. Never rejects.
 */
export function throwBriefAway(
  token: string,
  postingId: number,
  briefId: number,
  signal?: AbortSignal,
): Promise<ThrownAway> {
  return askWithin(BRIEF_TIMEOUT_MS, signal, async (requestSignal) => {
    const response = await request(token, `${postingId}/brief?brief=${briefId}`, 'DELETE', requestSignal)
    if (response.status === THROWN_AWAY) {
      return 'thrown-away'
    }
    return refusalOr(response.status, await response.json())
  })
}

/** What each request that is answered with the brief says when it did as asked. */
const DONE: Record<'GET' | 'POST', number> = {
  GET: 200 satisfies keyof BriefRoute['get']['responses'],
  POST: 202 satisfies keyof BriefRoute['post']['responses'],
}

function ask(
  token: string,
  postingId: number,
  method: 'GET' | 'POST',
  signal: AbortSignal | undefined,
): Promise<BriefRead> {
  return askWithin(BRIEF_TIMEOUT_MS, signal, async (requestSignal): Promise<Got | Refused | 'unavailable'> => {
    const response = await request(token, `${postingId}/brief`, method, requestSignal)
    const body: unknown = await response.json()
    if (response.status === DONE[method]) {
      return passes(body, BRIEF_FIELDS) ? { kind: 'brief', of: body as BriefOfJob } : 'unavailable'
    }
    return isNoSuchLead(response.status, body)
      ? { kind: 'refused', message: NOT_RATED }
      : refusalOr(response.status, body)
  })
}

function refusalOr(status: number, body: unknown): Refused | 'unavailable' {
  const message = refusedSentence(status, body)
  return message === null ? 'unavailable' : { kind: 'refused', message }
}

function request(
  token: string,
  path: string,
  method: string,
  signal: AbortSignal,
): Promise<Response> {
  return fetch(`/api/leads/${path}`, {
    method,
    headers: { Authorization: `Bearer ${token}` },
    signal,
  })
}
