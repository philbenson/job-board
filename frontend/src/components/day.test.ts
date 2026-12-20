import { afterEach, describe, expect, it, vi } from 'vitest'
import { dayText, todayHere } from './day.ts'

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllEnvs()
})

// A day is written from midnight in London, which is still the day before in
// New York, and already the next one on Kiritimati for what is written there.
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
