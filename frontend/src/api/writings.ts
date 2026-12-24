import { askWithin } from './askWithin.ts'
import { type Check, isDate, isYesOrNo, orNull, wholeFrom } from './checks.ts'
import { isFailureCode } from './interview.ts'
import { isNoSuchLead } from './leadRefused.ts'
import { refusedSentence } from './refusedSentence.ts'
import type { components, paths } from './schema.ts'

/** How any one kind of thing written about a job stands, besides what was written. */
export type Standing = Omit<components['schemas']['BriefOfJob'], 'brief'>

/** The service did not do as it was asked, with the sentence to show for it. */
export type Refused = { kind: 'refused'; message: string }

export type Failure = 'unavailable' | 'aborted'

/** What asking how it stands came to, or asking for a change that is answered with that. */
export type Read<Of> = { kind: 'stands'; of: Of } | Refused | Failure

/** What throwing one away came to; refused, it is not the one that stands. */
export type ThrownAway = 'thrown-away' | Refused | Failure

// Each route reads or writes a few rows and starts at most a task, never
// waiting on the model, so a reply slower than this is no reply at all.
export const WRITING_TIMEOUT_MS = 5_000

const NOT_RATED = 'This job is no longer among those rated for you.'

export const isCount = wholeFrom(0, Number.MAX_SAFE_INTEGER)
export const isNumber = wholeFrom(1, Number.MAX_SAFE_INTEGER)

export const listOf =
  (check: Check): Check =>
  (value) =>
    Array.isArray(value) && value.every(check)

export const STANDING_FIELDS: Record<keyof Standing, Check> = {
  running: isYesOrNo,
  last_asked: orNull(isNumber),
  // One this page does not know means it is older than the service, and only a
  // reload brings the newer, so the whole body reads as no answer.
  failure: orNull(isFailureCode),
  left: isCount,
  a_day: isCount,
  next_at: orNull(isDate),
}

type Brief = paths['/leads/{posting_id}/brief']
type Resume = paths['/leads/{posting_id}/resume']
type ResumeText = paths['/leads/{posting_id}/resume/text']

/** What each request that is answered with how it stands says when it did as asked. */
const DONE = {
  GET: 200 satisfies keyof Brief['get']['responses'] & keyof Resume['get']['responses'],
  POST: 202 satisfies keyof Brief['post']['responses'] & keyof Resume['post']['responses'],
  PUT: 200 satisfies keyof ResumeText['put']['responses'],
}

/** What a route answers when there is none any more, whether or not there was. */
const THROWN_AWAY: keyof Brief['delete']['responses'] & keyof Resume['delete']['responses'] = 204

/**
 * Asks a route of a job, named from the posting's number on, that is answered
 * with how things stand. Resolves to that only for the status that says it did
 * as asked and a body that `isOf` passes; to the sentence to show when the job
 * is not rated for the person or the service will not; to "unavailable" for any
 * other answer, a failed request or none within WRITING_TIMEOUT_MS, after which
 * a change may have been made all the same; and to "aborted" for the caller's
 * abort. Never rejects.
 */
export function askHowItStands<Of extends Standing>(
  token: string,
  { method, path, body }: { method: keyof typeof DONE; path: string; body?: unknown },
  isOf: Check,
  signal: AbortSignal | undefined,
): Promise<Read<Of>> {
  return askWithin(WRITING_TIMEOUT_MS, signal, async (requestSignal): Promise<Read<Of>> => {
    const response = await request(token, path, method, requestSignal, body)
    const answer: unknown = await response.json()
    if (response.status === DONE[method]) {
      return isOf(answer) ? { kind: 'stands', of: answer as Of } : 'unavailable'
    }
    return isNoSuchLead(response.status, answer)
      ? { kind: 'refused', message: NOT_RATED }
      : refusalOr(response.status, answer)
  })
}

/**
 * Asks a route of a job to throw away the one its path names, which is safe to
 * ask for twice. Resolves to the sentence to show when that is not the one that
 * stands, which is left as it is, and otherwise like askHowItStands.
 */
export function askToThrowAway(
  token: string,
  path: string,
  signal: AbortSignal | undefined,
): Promise<ThrownAway> {
  return askWithin(WRITING_TIMEOUT_MS, signal, async (requestSignal) => {
    const response = await request(token, path, 'DELETE', requestSignal)
    if (response.status === THROWN_AWAY) {
      return 'thrown-away'
    }
    return refusalOr(response.status, await response.json())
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
  body?: unknown,
): Promise<Response> {
  const headers = { Authorization: `Bearer ${token}` }
  return fetch(`/api/leads/${path}`, {
    method,
    signal,
    ...(body === undefined
      ? { headers }
      : {
          headers: { ...headers, 'Content-Type': 'application/json' },
          body: JSON.stringify(body),
        }),
  })
}
