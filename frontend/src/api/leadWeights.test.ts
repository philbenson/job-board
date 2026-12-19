import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  fetchLeadWeights,
  LEAD_WEIGHTS_TIMEOUT_MS,
  type LeadWeightsBody,
  saveLeadWeights,
} from './leadWeights.ts'

const TOKEN = 'header.payload.signature'

const DEFAULTS = { fit: 35, newness: 25, pay: 15, place: 15 }
const WEIGHTS = { fit: 50, newness: 0, pay: 40, place: 10 }
const ANSWER: LeadWeightsBody = { weights: WEIGHTS, defaults: DEFAULTS }

function answers(status: number, body: unknown) {
  const fetchMock = vi.fn((_url: string, _init?: RequestInit) =>
    Promise.resolve(new Response(JSON.stringify(body), { status })),
  )
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const CLIENTS = [
  ['reading', (signal?: AbortSignal) => fetchLeadWeights(TOKEN, signal), 'loaded'],
  ['saving', (signal?: AbortSignal) => saveLeadWeights(TOKEN, WEIGHTS, signal), 'saved'],
] as const

describe('the lead weights client', () => {
  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('reads the weights with the session token', async () => {
    const fetchMock = answers(200, ANSWER)

    await fetchLeadWeights(TOKEN)

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/lead-weights')
    expect(init?.method).toBeUndefined()
    expect(init?.headers).toEqual({ Authorization: `Bearer ${TOKEN}` })
  })

  it('saves all four weights with the session token', async () => {
    const fetchMock = answers(200, ANSWER)

    await saveLeadWeights(TOKEN, WEIGHTS)

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/lead-weights')
    expect(init?.method).toBe('PUT')
    expect(init?.headers).toEqual({
      Authorization: `Bearer ${TOKEN}`,
      'Content-Type': 'application/json',
    })
    expect(JSON.parse(String(init?.body))).toEqual(WEIGHTS)
  })

  describe.each(CLIENTS)('%s', (_name, ask, kind) => {
    it('gives the weights and the defaults of a 200', async () => {
      answers(200, ANSWER)

      expect(await ask()).toEqual({ kind, ...ANSWER })
    })

    it.each([
      ['no body', null],
      ['no defaults', { weights: WEIGHTS }],
      ['no weights', { defaults: DEFAULTS }],
      ['a part missing', { weights: { fit: 50, newness: 0, pay: 40 }, defaults: DEFAULTS }],
      ['a part this page does not know', { weights: { ...WEIGHTS, size: 5 }, defaults: DEFAULTS }],
      ['a weight that is text', { weights: { ...WEIGHTS, pay: '40' }, defaults: DEFAULTS }],
      ['a weight that is not whole', { weights: { ...WEIGHTS, pay: 0.4 }, defaults: DEFAULTS }],
      ['a weight below 0', { weights: { ...WEIGHTS, pay: -1 }, defaults: DEFAULTS }],
      ['a default above 100', { weights: WEIGHTS, defaults: { ...DEFAULTS, fit: 101 } }],
    ])('is unavailable for a 200 with %s', async (_case, body) => {
      answers(200, body)

      expect(await ask()).toBe('unavailable')
    })

    it.each([401, 404, 500])('is unavailable for a %i', async (status) => {
      answers(status, ANSWER)

      expect(await ask()).toBe('unavailable')
    })

    it('is unavailable when the request fails', async () => {
      vi.stubGlobal('fetch', vi.fn(() => Promise.reject(new TypeError('failed'))))

      expect(await ask()).toBe('unavailable')
    })

    it('is unavailable when no answer comes in time', async () => {
      vi.useFakeTimers()
      vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(() => {})))

      const asked = ask()
      await vi.advanceTimersByTimeAsync(LEAD_WEIGHTS_TIMEOUT_MS)

      expect(await asked).toBe('unavailable')
    })

    it("is aborted by the caller's abort", async () => {
      vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>(() => {})))
      const controller = new AbortController()

      const asked = ask(controller.signal)
      controller.abort()

      expect(await asked).toBe('aborted')
    })
  })

  it('gives the first rule a refused save broke, and the part it is about', async () => {
    answers(422, {
      detail: [
        { type: 'less_than_equal', loc: ['body', 'pay'], msg: 'Too high', input: 101 },
        { type: 'less_than_equal', loc: ['body', 'place'], msg: 'Also too high', input: 102 },
      ],
    })

    expect(await saveLeadWeights(TOKEN, { ...WEIGHTS, pay: 101 })).toEqual({
      kind: 'refused',
      message: 'Too high',
      part: 'pay',
    })
  })

  it.each([
    ['the whole body', ['body']],
    ['a part this page does not know', ['body', 'toString']],
    ['something other than the body', ['path', 'pay']],
    ['nothing', undefined],
  ])('names no part for a refusal about %s', async (_case, loc) => {
    answers(422, { detail: [{ type: 'weights_all_zero', loc, msg: 'Not all 0' }] })

    expect(await saveLeadWeights(TOKEN, WEIGHTS)).toEqual({
      kind: 'refused',
      message: 'Not all 0',
      part: null,
    })
  })

  it.each([
    ['no body', null],
    ['no detail', {}],
    ['an empty detail', { detail: [] }],
    ['no message', { detail: [{ loc: ['body', 'pay'] }] }],
  ])('is unavailable for a refusal with %s', async (_case, body) => {
    answers(422, body)

    expect(await saveLeadWeights(TOKEN, WEIGHTS)).toBe('unavailable')
  })
})
