import { type LeadQuery, WORKPLACE_NAMES } from '../../api/leads.ts'
import type { Choice } from '../controls/Fields.tsx'

/** How far back to look, in days, as text, since a select holds nothing else. */
export const WITHIN_CHOICES: readonly Choice<string>[] = [
  ['', 'Any time'],
  ['3', 'The last 3 days'],
  ['7', 'The last week'],
  ['14', 'The last 2 weeks'],
  ['30', 'The last 30 days'],
]

const EITHER = new Intl.ListFormat('en', { type: 'disjunction' })

/**
 * The conditions that the leads on show were found by, to say beside them: the boxes
 * may hold another search by then. Empty when there are none, whatever the order.
 */
export function searchedFor(query: LeadQuery): string {
  const asked: string[] = []
  if (query.company !== null) {
    asked.push(`company “${query.company}”`)
  }
  if (query.place !== null) {
    asked.push(`place “${query.place}”`)
  }
  if (query.workplaces.length > 0) {
    const names = query.workplaces.map((workplace) => WORKPLACE_NAMES[workplace].toLowerCase())
    asked.push(`workplace ${EITHER.format(names)}`)
  }
  const days = query.published_within_days
  if (days !== null) {
    const choice = WITHIN_CHOICES.find(([value]) => value === String(days))
    asked.push(`published in ${choice?.[1].toLowerCase() ?? `the last ${days} days`}`)
  }
  if (query.still_weighing) {
    asked.push('still being weighed')
  }
  return asked.join(', ')
}
