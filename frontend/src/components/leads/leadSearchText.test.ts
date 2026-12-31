import { describe, expect, it } from 'vitest'
import { EVERY_LEAD, type LeadQuery } from '../../api/leads.ts'
import { listSaid, searchedFor } from './leadSearchText.ts'

describe('what a search looked for', () => {
  it.each<[string, Partial<LeadQuery>]>([
    ['', {}],
    ['', { sort: 'newest', by_company: true }], // an order leaves nothing out
    ['company “Harbour”', { company: 'Harbour' }],
    ['workplace on site', { workplaces: ['on-site'] }],
    ['still being weighed', { still_weighing: true }],
    ['published in the last 30 days', { published_within_days: 30 }],
    ['published in the last 5 days', { published_within_days: 5 }], // no choice of the form
    [
      'company “Harbour”, place “Boston, MA”, workplace remote or hybrid, published in the last week, still being weighed',
      {
        company: 'Harbour',
        place: 'Boston, MA',
        workplaces: ['remote', 'hybrid'],
        published_within_days: 7,
        still_weighing: true,
      },
    ],
  ])('says %j', (said, asked) => {
    expect(searchedFor({ ...EVERY_LEAD, ...asked })).toBe(said)
  })
})

describe('what a list says of itself', () => {
  const boston = { place: 'Boston, MA' }
  it.each<[string, Partial<LeadQuery>, boolean]>([
    ['', {}, true],
    ['Only leads that match: place “Boston, MA”.', boston, true],
    [
      'No leads match: place “Boston, MA”. Ask for less, or clear the form to see them all.',
      boston,
      false,
    ],
    ['Only jobs that have closed. Clear the form to see the open ones.', { closed: true }, true],
    [
      'Only closed jobs that match: place “Boston, MA”. Clear the form to see the open ones.',
      { closed: true, ...boston },
      true,
    ],
    [
      'No closed jobs. A lead comes here once no board that you see it from lists it any longer, unless you said that you applied or passed. Clear the form to see the open ones.',
      { closed: true },
      false,
    ],
    [
      'No closed jobs match: place “Boston, MA”. Ask for less, or clear the form to see the open ones.',
      { closed: true, ...boston },
      false,
    ],
  ])('says %j', (said, asked, found) => {
    expect(listSaid({ ...EVERY_LEAD, ...asked }, found)).toBe(said)
  })
})
