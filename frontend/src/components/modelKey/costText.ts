/**
 * An estimated cost in words, coarse so that none looks exact: below a dollar up
 * to the next five cents, and from there to the nearest half dollar.
 */
export function costText(cents: number): string {
  const fives = Math.max(1, Math.ceil(cents / 5)) * 5
  if (fives < 100) {
    return `${fives} cents`
  }
  const dollars = Math.round(cents / 50) / 2
  return `$${dollars.toFixed(Number.isInteger(dollars) ? 0 : 2)}`
}

/** What a day with everything at its longest costs, up to the next five dollars. */
export function longestDayText(cents: number): string {
  return `$${Math.ceil(cents / 500) * 5}`
}
