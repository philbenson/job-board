import { afterEach, describe, expect, it, vi } from 'vitest'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import {
  fetchDropped,
  fetchFilterWords,
  previewFilterWords,
  saveFilterWords,
  type FilteredPosting,
} from './filters.ts'

const SALES = {
  posting_id: 7,
  title: 'Sales Engineer',
  company: 'Example Co',
  url: 'https://boards.example.com/jobs/7',
  source: 'greenhouse',
  kind: 'word',
  word: 'sales',
} satisfies FilteredPosting

const NONE = { postings: [], total: 0 }

function answer(status: number, body: unknown): Promise<Response> {
  return Promise.resolve(
    new Response(typeof body === 'string' ? body : JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    }),
  )
}

function stubFetch(reply: (url: string, init?: RequestInit) => Promise<Response>) {
  const fetchMock = vi.fn(reply)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => {
  vi.unstubAllGlobals()
})

// Every exchange, with an answer it takes, so each is held to the same rules.
const EXCHANGES = [
  {
    name: 'fetchFilterWords',
    ask: (signal?: AbortSignal) => fetchFilterWords(signedIn, signal),
    sends: { method: 'GET', url: '/api/filters/words', body: undefined },
    good: { words: ['sales'] },
    noAnswer: 'not-sent',
    unreadable: 'page-too-old',
    bad: [{}, { words: 'sales' }, { words: [7] }],
  },
  {
    name: 'saveFilterWords',
    ask: (signal?: AbortSignal) => saveFilterWords(signedIn, ['Sales', 'sales'], signal),
    sends: { method: 'PUT', url: '/api/filters/words', body: { words: ['Sales', 'sales'] } },
    good: { words: ['Sales'] },
    noAnswer: 'unknown',
    unreadable: 'unknown',
    bad: [{}, { words: null }],
  },
  {
    name: 'previewFilterWords',
    ask: (signal?: AbortSignal) => previewFilterWords(signedIn, ['sales'], signal),
    sends: { method: 'POST', url: '/api/filters/words/preview', body: { words: ['sales'] } },
    good: { drops: { postings: [SALES], total: 3 }, lets_back: NONE },
    noAnswer: 'not-sent',
    unreadable: 'page-too-old',
    bad: [{ drops: NONE }, { drops: NONE, lets_back: { postings: [SALES], total: 0 } }],
  },
  {
    name: 'fetchDropped',
    ask: (signal?: AbortSignal) => fetchDropped(signedIn, signal),
    sends: { method: 'GET', url: '/api/filters/dropped', body: undefined },
    good: { postings: [SALES], total: 3 },
    noAnswer: 'not-sent',
    unreadable: 'page-too-old',
    bad: [
      { postings: [SALES] },
      { postings: [SALES], total: 0 },
      { postings: [{ ...SALES, kind: 'salary' }], total: 1 },
      { postings: [{ ...SALES, posting_id: '7' }], total: 1 },
      { postings: [{ ...SALES, url: null }], total: 1 },
      { postings: [{ ...SALES, source: undefined }], total: 1 },
      { postings: [{ ...SALES, word: undefined }], total: 1 },
      { postings: [null], total: 1 },
    ],
  },
]

describe.each(EXCHANGES)('$name', ({ ask, sends, good, noAnswer, unreadable, bad }) => {
  it('asks its route with the token as a bearer token and reads a 200', async () => {
    const fetchMock = stubFetch(() => answer(200, good))

    expect(await ask()).toEqual(good)

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toBe(sends.url)
    expect(init.method).toBe(sends.method)
    expect(new Headers(init.headers).get('Authorization')).toBe(`Bearer ${TOKEN}`)
    expect(init.body === undefined ? undefined : JSON.parse(init.body as string)).toEqual(
      sends.body,
    )
  })

  it.each([404, 500])('has no answer for a %i', async (status) => {
    stubFetch(() => answer(status, good))

    expect(await ask()).toBe(noAnswer)
  })

  it('takes no 200 of any other shape', async () => {
    for (const body of [...bad, null]) {
      stubFetch(() => answer(200, body))

      expect(await ask(), JSON.stringify(body)).toBe(unreadable)
    }
    stubFetch(() => answer(200, 'not JSON'))

    expect(await ask()).toBe(noAnswer)
  })
})

describe.each([
  { name: 'saveFilterWords', send: saveFilterWords, noAnswer: 'unknown' },
  { name: 'previewFilterWords', send: previewFilterWords, noAnswer: 'not-sent' },
])('$name', ({ send, noAnswer }) => {
  it("answers a 422 with the backend's rule and the entry it points at", async () => {
    stubFetch(() =>
      answer(422, {
        detail: [{ type: 'word_blank', loc: ['body', 'words', 1], msg: 'A word cannot be blank' }],
      }),
    )

    expect(await send(signedIn, ['sales', ' '])).toEqual({
      refused: 'A word cannot be blank',
      at: ['words', 1],
    })
  })

  it('has no answer for a 422 that names no rule', async () => {
    stubFetch(() => answer(422, { detail: 'no' }))

    expect(await send(signedIn, ['sales'])).toBe(noAnswer)
  })
})

describe('previewFilterWords', () => {
  it('is busy for the 503 that says a check is already running, and no other', async () => {
    const busy = { detail: 'A check is already running; try again in a moment' }
    stubFetch(() => answer(503, busy))
    expect(await previewFilterWords(signedIn, ['sales'])).toBe('busy')

    for (const body of [{ detail: 'down' }, {}, null, 'not json']) {
      stubFetch(() => answer(503, body))
      expect(await previewFilterWords(signedIn, ['sales'])).toBe('not-sent')
    }
  })
})
