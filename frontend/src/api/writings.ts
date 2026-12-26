import { type Check, isDate, isYesOrNo, orNull, wholeFrom } from './checks.ts'
import { isFailureCode } from './interview.ts'
import { isNoSuchLead } from './leadRefused.ts'
import { refusalIn } from './refusals.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
import type { components, paths } from './schema.ts'

/** How any one kind of thing written about a job stands, besides what was written. */
export type WritingStanding = Omit<components['schemas']['BriefOfJob'], 'brief'>

/** What asking how it stands came to, or asking for a change that is answered with that. */
export type Read<Of> = Outcome<{ stands: Of } | Refused>

/** What throwing one away came to; refused, it is not the one that stands. */
export type ThrownAway = Outcome<'thrown-away' | Refused>

const NOT_RATED = 'This job is no longer among those rated for you.'

export const isCount = wholeFrom(0, Number.MAX_SAFE_INTEGER)
export const isNumber = wholeFrom(1, Number.MAX_SAFE_INTEGER)

export const listOf =
  (check: Check): Check =>
  (value) =>
    Array.isArray(value) && value.every(check)

export const STANDING_FIELDS: Record<keyof WritingStanding, Check> = {
  running: isYesOrNo,
  last_asked: orNull(isNumber),
  // One this page does not know means it is older than the service, and only a
  // reload brings the newer, so the whole body reads as "page-too-old".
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
 * with how things stand. A change comes back as it runs: the route starts a
 * task and does not wait for the model. Refused when the job is not rated for
 * the person or the service will not.
 */
export function askHowItStands<Of extends WritingStanding>(
  getToken: GetToken,
  { method, path, body }: { method: keyof typeof DONE; path: string; body?: unknown },
  isOf: Check,
  signal: AbortSignal | undefined,
): Promise<Read<Of>> {
  return request<{ stands: Of } | Refused>({
    getToken,
    path: `/leads/${path}`,
    method,
    json: body,
    signal,
    read: (status, answer) => {
      if (status === DONE[method]) {
        return isOf(answer) ? { stands: answer as Of } : null
      }
      return isNoSuchLead(status, answer) ? { refused: NOT_RATED } : refusalIn(status, answer)
    },
  })
}

/**
 * Asks a route of a job to throw away the one its path names, which is safe to
 * ask for twice. Refused when that is not the one that stands, which is left as
 * it is.
 */
export function askToThrowAway(
  getToken: GetToken,
  path: string,
  signal: AbortSignal | undefined,
): Promise<ThrownAway> {
  return request<'thrown-away' | Refused>({
    getToken,
    path: `/leads/${path}`,
    method: 'DELETE',
    signal,
    read: (status, body) => (status === THROWN_AWAY ? 'thrown-away' : refusalIn(status, body)),
  })
}
