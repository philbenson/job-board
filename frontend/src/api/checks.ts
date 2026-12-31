import { HIGHEST_FIT, HIGHEST_SCORE, LOWEST_SCORE } from './serviceLimits.ts'

/**
 * What a client asks of one field of an answer before the page shows it. The clients
 * key their checks, and the values a field may have, by the generated types: one the
 * backend adds or renames then fails the type check until it is listed. A sentence of
 * the backend's that a client looks for is typed by them too, never as a plain
 * `string`: another wording of it then fails the type check, where no test would tell.
 */
export type Check = (value: unknown) => boolean

export function isText(value: unknown): boolean {
  return typeof value === 'string'
}

export function isYesOrNo(value: unknown): boolean {
  return typeof value === 'boolean'
}

export function isDate(value: unknown): boolean {
  return typeof value === 'string' && !Number.isNaN(Date.parse(value))
}

/**
 * A day with no time, as `2026-12-18`. Some browsers read one no month has, as February
 * 30, as a day of the next month, so it must also read back the same.
 */
export function isDay(value: unknown): boolean {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return false
  }
  const midnight = new Date(`${value}T00:00:00Z`)
  return !Number.isNaN(midnight.getTime()) && midnight.toISOString().startsWith(value)
}

/**
 * The address of a provider's own page, which the page makes a link of: never
 * `javascript:`.
 */
export function isPageAddress(value: unknown): boolean {
  return typeof value === 'string' && value.startsWith('https://')
}

export function orNull(check: Check): Check {
  return (value) => value === null || check(value)
}

/** Whether a value is one that `names` lists, which the generated type of the field keys. */
export function isOneOf(value: unknown, names: object): boolean {
  return typeof value === 'string' && Object.hasOwn(names, value)
}

export function wholeFrom(lowest: number, highest: number): Check {
  return (value) =>
    Number.isInteger(value) && (value as number) >= lowest && (value as number) <= highest
}

export const isScore: Check = wholeFrom(LOWEST_SCORE, HIGHEST_SCORE)
export const isFit: Check = wholeFrom(0, HIGHEST_FIT)

/**
 * A body's fields by the names of its type, or null for anything but an object. Every
 * field may be missing or of any type until checked.
 */
export function fieldsOf<T>(body: unknown): Partial<Record<keyof T, unknown>> | null {
  return typeof body === 'object' && body !== null && !Array.isArray(body)
    ? (body as Partial<Record<keyof T, unknown>>)
    : null
}

export function passes<Name extends string>(value: unknown, checks: Record<Name, Check>): boolean {
  const fields = fieldsOf<Record<Name, unknown>>(value)
  return (
    fields !== null &&
    Object.entries<Check>(checks).every(([name, check]) => check(fields[name as Name]))
  )
}
