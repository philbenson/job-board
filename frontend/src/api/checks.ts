/** What a client asks of one field of an answer before the page shows it. */
export type Check = (value: unknown) => boolean

// The backend's scales, which it holds every rating to.
const LOWEST_SCORE = 1
const HIGHEST_SCORE = 5
const HIGHEST_FIT = 100

export function isText(value: unknown): boolean {
  return typeof value === 'string'
}

export function isYesOrNo(value: unknown): boolean {
  return typeof value === 'boolean'
}

/** A date the page can format: text that parses as one. */
export function isDate(value: unknown): boolean {
  return typeof value === 'string' && !Number.isNaN(Date.parse(value))
}

/**
 * A day with no time, as `2026-12-18`. One no month has, as February 30, parses
 * in some browsers as a day of the next month, so it must also read back the same.
 */
export function isDay(value: unknown): boolean {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) {
    return false
  }
  const midnight = new Date(`${value}T00:00:00Z`)
  return !Number.isNaN(midnight.getTime()) && midnight.toISOString().startsWith(value)
}

/** The address of a provider's own page, which the page makes a link of: never `javascript:`. */
export function isPageAddress(value: unknown): boolean {
  return typeof value === 'string' && value.startsWith('https://')
}

export function orNull(check: Check): Check {
  return (value) => value === null || check(value)
}

export function wholeFrom(lowest: number, highest: number): Check {
  return (value) =>
    Number.isInteger(value) && (value as number) >= lowest && (value as number) <= highest
}

export const isScore: Check = wholeFrom(LOWEST_SCORE, HIGHEST_SCORE)
export const isFit: Check = wholeFrom(0, HIGHEST_FIT)

/**
 * A body's fields by the names of its type, which ties them to the backend's,
 * or null for anything but an object. Every field may be missing or of any
 * type until checked.
 */
export function fieldsOf<T>(body: unknown): Partial<Record<keyof T, unknown>> | null {
  return typeof body === 'object' && body !== null && !Array.isArray(body)
    ? (body as Partial<Record<keyof T, unknown>>)
    : null
}

/** Whether a value is an object whose every field named in `checks` passes its own. */
export function passes<Name extends string>(value: unknown, checks: Record<Name, Check>): boolean {
  const fields = fieldsOf<Record<Name, unknown>>(value)
  return (
    fields !== null &&
    Object.entries<Check>(checks).every(([name, check]) => check(fields[name as Name]))
  )
}
