import { afterEach, describe, expect, it, vi } from 'vitest'
import { dayText, isToCome, todayHere } from './dayText.ts'

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllEnvs()
})

// A day is read as midnight in London, which is still the day before in New York
// and the afternoon of that day on Kiritimati.
describe.each(['America/New_York', 'Europe/London', 'Pacific/Kiritimati'])('in %s', (zone) => {
  it('writes the day the service gave and no other', () => {
    vi.stubEnv('TZ', zone)
    expect(new Date(2026, 11, 18).getTimezoneOffset()).toBe(
      { 'America/New_York': 300, 'Europe/London': 0, 'Pacific/Kiritimati': -840 }[zone],
    )

    const noonHere = new Date(2026, 11, 18, 12)
    expect(dayText('2026-12-18')).toBe(
      new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(noonHere),
    )
  })
})

// The service keeps a day gone by as its noon in UTC, and today as the moment it was given.
describe('dayGiven', () => {
  it.each([
    ['America/New_York', '2026-12-18T12:00:00Z'],
    ['Pacific/Kiritimati', '2026-12-18T12:00:00Z'],
    ['Asia/Tokyo', '2026-12-17T23:00:00Z'],
    ['America/New_York', '2026-12-19T03:00:00Z'],
  ])('is the 18th in %s for %s', async (zone, moment) => {
    vi.stubEnv('TZ', zone)
    vi.resetModules() // the module reads the zone once, as it loads
    const { dayGiven, dayGivenToField } = await import('./dayText.ts')

    expect(dayGiven(moment)).toBe(dayText('2026-12-18'))
    expect(dayGivenToField(moment)).toBe('2026-12-18')
  })
})

describe('isToCome', () => {
  it.each([
    ['2026-12-17', false],
    ['2026-12-18', false],
    ['2026-12-19', true],
    ['2027-01-01', true],
  ])('of %s, on the 18th, is %s', (day, toCome) => {
    vi.useFakeTimers({ now: new Date(2026, 11, 18, 9) })

    expect(isToCome(day)).toBe(toCome)
  })
})

describe('todayHere', () => {
  it.each([
    ['America/New_York', '2026-01-01T04:59:00Z', '2025-12-31'],
    ['America/New_York', '2026-01-01T05:00:00Z', '2026-01-01'],
    ['Pacific/Kiritimati', '2026-12-18T10:00:00Z', '2026-12-19'],
  ])('is the day it is in %s at %s', (zone, now, day) => {
    vi.stubEnv('TZ', zone)
    vi.useFakeTimers({ now: new Date(now) })

    expect(todayHere()).toBe(day)
  })
})
