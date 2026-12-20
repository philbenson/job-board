// A day the service gives is a date with no time and no zone. Read as a moment
// it is midnight in London, which is the day before anywhere west of there, so
// it is read and written in one zone, and which one no longer matters.
const DAY = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeZone: 'UTC' })

/** A day such as `2026-12-18`, as the person's own locale writes it. */
export function dayText(day: string): string {
  return DAY.format(new Date(`${day}T00:00:00Z`))
}

/** Today where the person is, as `2026-12-18`. */
export function todayHere(): string {
  const now = new Date()
  const year = String(now.getFullYear()).padStart(4, '0')
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}
