// The person's own locale, from the browser.
const DATE = new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' })

/** The day of a time the service gave, as the person's own locale writes it. */
export function dateText(iso: string): string {
  return DATE.format(new Date(iso))
}
