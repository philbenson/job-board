import { type Check, fieldsOf, isDate, isDay, isText, orNull } from './checks.ts'
import type { paths } from './schema.ts'

type AddRoute = paths['/marks/{posting_id}/updates']['post']

/** One thing that happened after the person applied for a job, on its day. */
export type Update = AddRoute['responses'][201]['content']['application/json']

/** How far an application had come, as the service names it. */
export type Stage = Update['stage']

/** Each stage in the words the page says it in, in the order a hiring process runs. */
export const STAGE_NAMES: Record<Stage, string> = {
  'heard-back': 'Heard back',
  'recruiter-screen': 'Recruiter screen',
  interview: 'Interview',
  'final-round': 'Final round',
  offer: 'Offer',
  rejected: 'Rejected',
  withdrew: 'Withdrew',
  'no-response': 'No response',
}

// Keyed by the body's own names, so one the backend adds or renames fails the
// type check here until it is listed.
const UPDATE_FIELDS: Record<keyof Update, Check> = {
  id: Number.isInteger,
  happened_on: isDay,
  stage: (value) => typeof value === 'string' && Object.hasOwn(STAGE_NAMES, value),
  note: orNull(isText),
  written_at: isDate,
}

export function isUpdate(body: unknown): body is Update {
  const fields = fieldsOf<Update>(body)
  return (
    fields !== null &&
    Object.entries(UPDATE_FIELDS).every(([name, check]) => check(fields[name as keyof Update]))
  )
}
