import { afterEach, describe, expect, it, vi } from 'vitest'
import { fetchUsage, USAGE_TIMEOUT_MS, type UsageBody, type UsageLine } from './usage.ts'

const TOKEN = 'header.payload.signature'

const RATING: UsageLine = {
  purpose: 'scoring',
  model: 'claude-opus-5-5',
  calls: 28,
  input_tokens: 74_000,
  cache_read_tokens: 60_000,
  cache_write_tokens: 2_600,
  output_tokens: 21_000,
  estimated_cents: 120,
}
const UNPRICED: UsageLine = {
  ...RATING,
  purpose: 'interview',
  model: 'some-other-model',
  estimated_cents: null,
}
const BY_ANTHROPIC: UsageBody['priced_by'][number] = {
  name: 'Anthropic',
  prices_read_on: '2026-12-24',
  usage_page: 'https://platform.claude.com/spending/api-usage',
}
const ANSWER: UsageBody = {
  days: 30,
  lines: [RATING, UNPRICED],
  estimated_cents: 120,
  some_costs_missing: true,
  priced_by: [BY_ANTHROPIC],
  counted_since: '2026-12-26',
}
const NOTHING: UsageBody = {
  days: 30,
  lines: [],
  estimated_cents: null,
  some_costs_missing: false,
  priced_by: [],
  counted_since: null,
}

function answers(status: number, body: unknown) {
  const fetchMock = vi.fn((_url: string, _init?: RequestInit) =>
    Promise.resolve(new Response(JSON.stringify(body), { status })),
  )
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

describe('fetchUsage', () => {
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('reads the usage with the session token', async () => {
    const fetchMock = answers(200, ANSWER)

    await fetchUsage(TOKEN)

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/usage')
    expect(init?.headers).toEqual({ Authorization: `Bearer ${TOKEN}` })
  })

  it.each([
    ['with a cost that is not known', ANSWER],
    ['of a key nothing was counted for', NOTHING],
  ])('gives the usage of a 200 %s', async (_case, body) => {
    answers(200, body)

    expect(await fetchUsage(TOKEN)).toEqual({ kind: 'loaded', usage: body })
  })

  it.each([
    ['no body', null],
    ['no lines', { ...ANSWER, lines: undefined }],
    ['a line that is not an object', { ...ANSWER, lines: [null] }],
    ['a purpose this page has no words for', { ...ANSWER, lines: [{ ...RATING, purpose: 'toString' }] }],
    ['a line that names no model', { ...ANSWER, lines: [{ ...RATING, model: undefined }] }],
    ['a count that is text', { ...ANSWER, lines: [{ ...RATING, calls: '28' }] }],
    ['a count below 0', { ...ANSWER, lines: [{ ...RATING, output_tokens: -1 }] }],
    ['a cost that is not whole cents', { ...ANSWER, lines: [{ ...RATING, estimated_cents: 0.4 }] }],
    ['a line that leaves its cost out', { ...ANSWER, lines: [{ ...RATING, estimated_cents: undefined }] }],
    ['no total', { ...ANSWER, estimated_cents: undefined }],
    ['no word on whether costs are missing', { ...ANSWER, some_costs_missing: undefined }],
    ['no count of days', { ...ANSWER, days: undefined }],
    ['no word on whose prices they are', { ...ANSWER, priced_by: undefined }],
    [
      'prices read on no day',
      { ...ANSWER, priced_by: [{ ...BY_ANTHROPIC, prices_read_on: 'lately' }] },
    ],
    [
      'a page that is not on the web',
      { ...ANSWER, priced_by: [{ ...BY_ANTHROPIC, usage_page: 'javascript:alert(1)' }] },
    ],
    ['a first day that is no day', { ...ANSWER, counted_since: '2026-02-30' }],
  ])('is unavailable for a 200 with %s', async (_case, body) => {
    answers(200, body)

    expect(await fetchUsage(TOKEN)).toBe('unavailable')
  })

  it.each([401, 404, 500])('is unavailable for a %i', async (status) => {
    answers(status, ANSWER)

    expect(await fetchUsage(TOKEN)).toBe('unavailable')
  })

  it('is unavailable when the request fails', async () => {
    vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('failed'))))

    expect(await fetchUsage(TOKEN)).toBe('unavailable')
  })

  it('is unavailable when no answer comes in time', async () => {
    vi.useFakeTimers()
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(() => {})))

    const asked = fetchUsage(TOKEN)
    await vi.advanceTimersByTimeAsync(USAGE_TIMEOUT_MS)

    expect(await asked).toBe('unavailable')
  })

  it("is aborted by the caller's abort", async () => {
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(() => {})))
    const controller = new AbortController()

    const asked = fetchUsage(TOKEN, controller.signal)
    controller.abort()

    expect(await asked).toBe('aborted')
  })
})
