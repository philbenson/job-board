// A day the service gives has no time and no zone. Read as a moment it is midnight in
// UTC, which is still the day before in the Americas. Reading and writing it in one
// zone gives the day back, whichever zone that is.
const DAY = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeZone: 'UTC' })

/** A day such as `2026-12-18`, as the person's own locale writes it. */
export function dayText(day: string): string {
  return DAY.format(new Date(`${day}T00:00:00Z`))
}

const DAY_OF_MOMENT = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' })

/** The day of a moment, where the person is and as their own locale writes it. */
export function dayOfMoment(moment: string): string {
  return DAY_OF_MOMENT.format(new Date(moment))
}

const DAY_LENGTH = 86_400_000 // in milliseconds

/**
 * A day that the person gave. The service keeps a day gone by as its noon in UTC, which is
 * already the next day where the clock is twelve hours or more ahead. It keeps today as the
 * moment they gave it, which can be another day in UTC.
 */
export function dayGiven(moment: string): string {
  const given = new Date(moment)
  const isNoon = given.getTime() % DAY_LENGTH === DAY_LENGTH / 2
  return (isNoon ? DAY : DAY_OF_MOMENT).format(given)
}

/** Today where the person is, as `2026-12-18`. */
export function todayHere(): string {
  const now = new Date()
  const year = String(now.getFullYear()).padStart(4, '0')
  const month = String(now.getMonth() + 1).padStart(2, '0')
  const day = String(now.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}
