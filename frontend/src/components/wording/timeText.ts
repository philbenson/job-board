/** A time in the browser's own locale and time zone, to the minute. */
export function timeText(when: Date): string {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(when)
}
