import { fieldsOf } from './checks.ts'
import type { Refused } from './request.ts'

/** A rule that a body broke, with where in the request it did; `at` may be of any type. */
export type Problem = { says: string; at: unknown }

/** The first rule that a 422 names, or null when it is not a list of them. */
export function firstProblem(body: unknown): Problem | null {
  const detail = fieldsOf<{ detail: unknown }>(body)?.detail
  const first = Array.isArray(detail) ? fieldsOf<{ msg: string; loc: unknown }>(detail[0]) : null
  return typeof first?.msg === 'string' && first.msg !== ''
    ? { says: first.msg, at: first.loc }
    : null
}

/** An answer whose `detail` is a sentence for the person, as a refusal, or null. */
export function refusedFor(body: unknown): Refused | null {
  const detail = fieldsOf<{ detail: unknown }>(body)?.detail
  return typeof detail === 'string' && detail !== '' ? { refused: detail } : null
}

/**
 * What the service said of a change it refused, as a sentence to show: its own
 * for a 409 or a 429, and for a 422 the first of its text rules that what was
 * typed does not keep, which it says without a full stop. Null when it said
 * neither.
 */
export function refusalIn(status: number, body: unknown): Refused | null {
  if (status === 409 || status === 429) {
    return refusedFor(body)
  }
  const problem = status === 422 ? firstProblem(body) : null
  return problem && { refused: `${problem.says}.` }
}
