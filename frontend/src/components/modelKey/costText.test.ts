import { describe, expect, it } from 'vitest'
import { costText, longestDayText } from './costText.ts'

describe('costText', () => {
  it.each([
    [0, '5 cents'],
    [3, '5 cents'],
    [8, '10 cents'],
    [95, '95 cents'],
    [96, '$1'],
    [124, '$1'],
    [143, '$1.50'],
    [260, '$2.50'],
    [328, '$3.50'],
    [1_000, '$10'],
  ])('writes %i cents as %s, so that no estimate looks exact', (cents, text) => {
    expect(costText(cents)).toBe(text)
  })

  it.each([
    [880, '$10'],
    [1_000, '$10'],
    [1_225, '$15'],
    [2_122, '$25'],
  ])('writes a longest day of %i cents as %s, never less than it came to', (cents, text) => {
    expect(longestDayText(cents)).toBe(text)
  })
})
