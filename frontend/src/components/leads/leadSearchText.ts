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

const TO_THE_OPEN = 'Clear the form to see the open ones.'
const NO_CLOSED_JOBS =
  'No closed jobs. A lead comes here once no board that you see it from lists it any longer, unless you said that you applied or passed.'

/**
 * What to say of the list on show: what it was found by, whether it holds the closed
 * jobs, and what to do when it is empty. Empty when they asked for every open lead.
 */
export function listSaid(query: LeadQuery, found: boolean): string {
  const by = searchedFor(query)
  if (query.closed) {
    if (by === '') {
      return `${found ? 'Only jobs that have closed.' : NO_CLOSED_JOBS} ${TO_THE_OPEN}`
    }
    return found
      ? `Only closed jobs that match: ${by}. ${TO_THE_OPEN}`
      : `No closed jobs match: ${by}. Ask for less, or clear the form to see the open ones.`
  }
  if (by === '') {
    return ''
  }
  return found
    ? `Only leads that match: ${by}.`
    : `No leads match: ${by}. Ask for less, or clear the form to see them all.`
}
