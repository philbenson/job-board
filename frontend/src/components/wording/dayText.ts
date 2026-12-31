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
  return (isNoon(given) ? DAY : DAY_OF_MOMENT).format(given)
}

/** The same day as `2026-12-18`, which is how a field takes it. */
export function dayGivenToField(moment: string): string {
  const given = new Date(moment)
  return isNoon(given) ? given.toISOString().slice(0, '2026-12-18'.length) : dayHere(given)
}

function isNoon(given: Date): boolean {
  return given.getTime() % DAY_LENGTH === DAY_LENGTH / 2
}

/** Today where the person is, as `2026-12-18`. */
export function todayHere(): string {
  return dayHere(new Date())
}

function dayHere(moment: Date): string {
  const year = String(moment.getFullYear()).padStart(4, '0')
  const month = String(moment.getMonth() + 1).padStart(2, '0')
  const day = String(moment.getDate()).padStart(2, '0')
  return `${year}-${month}-${day}`
}

export const DAY_TO_COME = 'That day is after today. Choose today or a day before it.'

/**
 * Whether a day is after the person's own today, which the service cannot know.
 *
 * The letters of two days compare as the days do only while both years have four digits.
 * A field takes a year of up to six, and any day in one of more than four is to come.
 */
export function isToCome(day: string): boolean {
  const today = todayHere()
  return day.length > today.length || day > today
}
