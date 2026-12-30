import { type Check, isDate, isYesOrNo, orNull, wholeFrom } from './checks.ts'
import { isFailureCode } from './interview.ts'
import { isNoSuchLead } from './leadRefused.ts'
import { refusalIn } from './refusals.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
import type { components, paths } from './schema.ts'

/** How anything a model writes about a job stands, besides what was written. */
export type WritingStanding = Omit<components['schemas']['BriefOfJob'], 'brief'>

/** Refused when the job is not rated for the person, or the service will not. */
export type Read<Of> = Outcome<{ stands: Of } | Refused>

/** Refused when the one named is not the one that stands, which is left as it is. */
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
  failure: orNull(isFailureCode),
  left: isCount,
  a_day: isCount,
  next_at: orNull(isDate),
}

type Brief = paths['/leads/{posting_id}/brief']
type Resume = paths['/leads/{posting_id}/resume']
type ResumeText = paths['/leads/{posting_id}/resume/text']

/** The status that says a request did as it was asked. */
const DONE = {
  GET: 200 satisfies keyof Brief['get']['responses'] & keyof Resume['get']['responses'],
  POST: 202 satisfies keyof Brief['post']['responses'] & keyof Resume['post']['responses'],
  PUT: 200 satisfies keyof ResumeText['put']['responses'],
}

/**
 * Asks a route of a job, whose path starts at the posting's number, how things stand or
 * for a change. What a model is asked to write comes back as it runs: the route does
 * not wait for the model.
 */
const THROWN_AWAY: keyof Brief['delete']['responses'] & keyof Resume['delete']['responses'] = 204

/**
 * Asks a route of a job, whose path starts at the posting's number, how things stand or
 * for a change. A change comes back as it runs: the route does not wait for the model.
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

/** Throws away the one that `path` names, which is safe to ask for twice. */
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
