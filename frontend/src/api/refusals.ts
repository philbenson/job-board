import { fieldsOf } from './checks.ts'
import type { Refused } from './request.ts'

/** A rule that a body broke, and where in the request it did. */
export type Problem = { says: string; at: unknown }

/**
 * `unfit` is set when what was typed is why, and not how things stand, as a limit
 * reached or a lead that has gone: only then does the form mark its box as wrong.
 */
export type RefusedForm = Refused & { unfit?: true }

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
 * The sentence to show for a change the service refused: its own for a 409 or a 429,
 * and for a 422 the first of its text rules that was broken, which it says without a
 * full stop. Null when it said neither.
 */
export function refusalIn(status: number, body: unknown): Refused | null {
  if (status === 409 || status === 429) {
    return refusedFor(body)
  }
  const problem = status === 422 ? firstProblem(body) : null
  return problem && { refused: `${problem.says}.` }
}

/** Marks a refusal `unfit` when the status says that what was sent is why. */
export function forForm(status: number, refusal: Refused | null): RefusedForm | null {
  return refusal !== null && status === 422 ? { ...refusal, unfit: true } : refusal
}

/**
 * A refusal with each field's own rule, by the field's path in what was sent:
 * `workplace_rating.score`, or `further_links.2.url` for the third of a list. The path is
 * empty for a rule about the whole. There are none when how things stand is why, and not
 * what was sent.
 */
export type RefusedFields = Refused & { fields?: Record<string, string> }

/** The first rule of each field that a 422 names, and the sentence of any other refusal. */
export function refusedFields(status: number, body: unknown): RefusedFields | null {
  const refusal = refusalIn(status, body)
  const detail = fieldsOf<{ detail: unknown }>(body)?.detail
  if (refusal === null || status !== 422 || !Array.isArray(detail)) {
    return refusal
  }
  const fields: Record<string, string> = {}
  for (const one of detail) {
    const problem = fieldsOf<{ msg: string; loc: unknown }>(one)
    if (typeof problem?.msg === 'string' && Array.isArray(problem.loc)) {
      // The first part says that it is of the body.
      fields[problem.loc.slice(1).join('.')] ??= `${problem.msg}.`
    }
  }
  return { ...refusal, fields }
}
