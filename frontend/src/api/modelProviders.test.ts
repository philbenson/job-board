import { afterEach, describe, expect, it, vi } from 'vitest'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import { ANTHROPIC, GOOGLE, MODEL_PROVIDERS_URL, OFFERED, OPENAI } from '../test/providerAnswers.ts'
import { isProviderCode, providerOf, readModelProviders } from './modelProviders.ts'

function serviceAnswers(status: number, body: string) {
  const fetchMock = vi.fn(async (_url: string, _init?: RequestInit) => new Response(body, { status }))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function read() {
  return readModelProviders(signedIn, new AbortController().signal)
}

describe('readModelProviders', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('gives the providers of a well-formed answer, asked with the token', async () => {
    const fetchMock = serviceAnswers(200, JSON.stringify(OFFERED))

    await expect(read()).resolves.toEqual({ offered: OFFERED })

    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe(MODEL_PROVIDERS_URL)
    expect(new Headers(init?.headers).get('Authorization')).toBe(`Bearer ${TOKEN}`)
  })

  it.each([
    ['one provider short', { ...OFFERED, providers: [ANTHROPIC, OPENAI] }],
    [
      'a provider the page has no steps for',
      { ...OFFERED, providers: [...OFFERED.providers, { ...OPENAI, code: 'other' }] },
    ],
    ['no name', { ...OFFERED, providers: [ANTHROPIC, OPENAI, { ...GOOGLE, name: null }] }],
    [
      'an address that would run as a script',
      {
        ...OFFERED,
        providers: [
          ANTHROPIC,
          OPENAI,
          { ...GOOGLE, turn_off_page: { name: 'page', address: 'javascript:alert(1)' } },
        ],
      },
    ],
    [
      'a cost that is no whole number of cents',
      {
        ...OFFERED,
        providers: [
          ANTHROPIC,
          OPENAI,
          { ...GOOGLE, costs: { ...GOOGLE.costs, hundred_ratings: 2.5 } },
        ],
      },
    ],
    ['no number of ratings a day', { ...OFFERED, ratings_a_day: null }],
  ])('says that the page is too old for an answer with %s', async (_what, body) => {
    serviceAnswers(200, JSON.stringify(body))

    await expect(read()).resolves.toBe('page-too-old')
  })

  it('has no answer for a failure and for no answer at all', async () => {
    serviceAnswers(500, JSON.stringify(OFFERED))
    await expect(read()).resolves.toBe('not-sent')

    vi.stubGlobal('fetch', () => Promise.reject(new TypeError('Failed to fetch')))
    await expect(read()).resolves.toBe('not-sent')
  })
})

it('finds a provider by its code, and knows the codes from anything else', () => {
  expect(providerOf(OFFERED, 'google')).toBe(GOOGLE)

  expect(['anthropic', 'openai', 'google'].every(isProviderCode)).toBe(true)
  // `toString` is a name every object answers to.
  expect(['other', 'toString', '', null, 3].some(isProviderCode)).toBe(false)
})
