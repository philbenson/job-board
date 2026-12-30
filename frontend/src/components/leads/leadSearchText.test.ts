import { describe, expect, it } from 'vitest'
import { EVERY_LEAD, type LeadQuery } from '../../api/leads.ts'
import { searchedFor } from './leadSearchText.ts'

describe('what a search looked for', () => {
  it.each<[string, Partial<LeadQuery>]>([
    ['', {}],
    ['', { sort: 'newest', by_company: true }], // an order leaves nothing out
    ['company “Harbour”', { company: 'Harbour' }],
    ['workplace on site', { workplaces: ['on-site'] }],
    ['published in the last 30 days', { published_within_days: 30 }],
    ['published in the last 5 days', { published_within_days: 5 }], // no choice of the form
    [
      'company “Harbour”, place “Boston, MA”, workplace remote or hybrid, published in the last week',
      {
        company: 'Harbour',
        place: 'Boston, MA',
        workplaces: ['remote', 'hybrid'],
        published_within_days: 7,
      },
    ],
  ])('says %j', (said, asked) => {
    expect(searchedFor({ ...EVERY_LEAD, ...asked })).toBe(said)
  })
})
