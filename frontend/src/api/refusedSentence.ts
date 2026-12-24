import { fieldsOf } from './checks.ts'

/**
 * What the service said of a change it refused, as a sentence to show: its own
 * for a 409 or a 429, and for a 422 the first of its text rules that what was
 * typed does not keep, which it says without a full stop. Null when it said
 * neither.
 */
export function refusedSentence(status: number, body: unknown): string | null {
  const detail = fieldsOf<{ detail: unknown }>(body)?.detail
  if ((status === 409 || status === 429) && typeof detail === 'string') {
    return detail
  }
  if (status === 422 && Array.isArray(detail)) {
    const said = fieldsOf<{ msg: string }>(detail[0])?.msg
    return typeof said === 'string' ? `${said}.` : null
  }
  return null
}
