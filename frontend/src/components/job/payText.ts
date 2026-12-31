import { grouped } from '../wording/textAndNumbers.ts'

export function dollars(amount: number): string {
  return `$${grouped(amount)}`
}

export function postedPayWords(low: number | null, high: number | null): string | false {
  if (low !== null && high !== null) {
    return low === high
      ? `Posted pay ${dollars(low)} a year`
      : `Posted pay ${dollars(low)} to ${dollars(high)} a year`
  }
  if (low !== null) {
    return `Posted pay from ${dollars(low)} a year`
  }
  return high !== null && `Posted pay up to ${dollars(high)} a year`
}
