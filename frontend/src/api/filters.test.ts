import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  fetchDropped,
  fetchFilterWords,
  FILTERS_TIMEOUT_MS,
  previewFilterWords,
  PREVIEW_TIMEOUT_MS,
  saveFilterWords,
  type FilteredPosting,
} from './filters.ts'

const TOKEN = 'header.payload.signature'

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

// A request that never answers, and fails the way fetch does when aborted.
function answerOnlyAbort(_url: string, init?: RequestInit): Promise<Response> {
  return new Promise<Response>((_resolve, reject) => {
    init?.signal?.addEventListener('abort', () => {
      reject(new DOMException('The request was aborted', 'AbortError'))
    })
  })
}

function stubFetch(reply: (url: string, init?: RequestInit) => Promise<Response>) {
  const fetchMock = vi.fn(reply)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

// Every exchange, with an answer it takes, so each is held to the same rules.
const EXCHANGES = [
  {
    name: 'fetchFilterWords',
    ask: (signal?: AbortSignal) => fetchFilterWords(TOKEN, signal),
    sends: { method: 'GET', url: '/api/filters/words', body: undefined },
    good: { words: ['sales'] },
    reads: { kind: 'loaded', words: ['sales'] },
    limit: FILTERS_TIMEOUT_MS,
    bad: [{}, { words: 'sales' }, { words: [7] }],
  },
  {
    name: 'saveFilterWords',
    ask: (signal?: AbortSignal) => saveFilterWords(TOKEN, ['Sales', 'sales'], signal),
    sends: { method: 'PUT', url: '/api/filters/words', body: { words: ['Sales', 'sales'] } },
    good: { words: ['Sales'] },
    reads: { kind: 'saved', words: ['Sales'] },
    limit: FILTERS_TIMEOUT_MS,
    bad: [{}, { words: null }],
  },
  {
    name: 'previewFilterWords',
    ask: (signal?: AbortSignal) => previewFilterWords(TOKEN, ['sales'], signal),
    sends: { method: 'POST', url: '/api/filters/words/preview', body: { words: ['sales'] } },
    good: { drops: { postings: [SALES], total: 3 }, lets_back: NONE },
    reads: { kind: 'previewed', preview: { drops: { postings: [SALES], total: 3 }, lets_back: NONE } },
    limit: PREVIEW_TIMEOUT_MS,
    bad: [{ drops: NONE }, { drops: NONE, lets_back: { postings: [SALES], total: 0 } }],
  },
  {
    name: 'fetchDropped',
    ask: (signal?: AbortSignal) => fetchDropped(TOKEN, signal),
    sends: { method: 'GET', url: '/api/filters/dropped', body: undefined },
    good: { postings: [SALES], total: 3 },
    reads: { kind: 'loaded', dropped: { postings: [SALES], total: 3 } },
    limit: FILTERS_TIMEOUT_MS,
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

describe.each(EXCHANGES)('$name', ({ ask, sends, good, reads, limit, bad }) => {
  it('asks its route with the token as a bearer token and reads a 200', async () => {
    const fetchMock = stubFetch(() => answer(200, good))

    expect(await ask()).toEqual(reads)

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toBe(sends.url)
    expect(init.method ?? 'GET').toBe(sends.method)
    expect(new Headers(init.headers).get('Authorization')).toBe(`Bearer ${TOKEN}`)
    expect(init.body === undefined ? undefined : JSON.parse(init.body as string)).toEqual(
      sends.body,
    )
  })

  it.each([401, 404, 500])('is unavailable for a %i', async (status) => {
    stubFetch(() => answer(status, good))

    expect(await ask()).toBe('unavailable')
  })

  it('is unavailable for a 200 of any other shape', async () => {
    for (const body of [...bad, null, 'not JSON']) {
      stubFetch(() => answer(200, body))

      expect(await ask(), JSON.stringify(body)).toBe('unavailable')
    }
  })

  it('is unavailable when the request fails', async () => {
    stubFetch(() => Promise.reject(new TypeError('Failed to fetch')))

    expect(await ask()).toBe('unavailable')
  })

  it('is unavailable once its time is up, and not before', async () => {
    vi.useFakeTimers()
    stubFetch(answerOnlyAbort)
    const settled = vi.fn()
    void ask().then(settled)

    await vi.advanceTimersByTimeAsync(limit - 1)
    expect(settled).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(1)

    expect(settled).toHaveBeenCalledWith('unavailable')
  })

  it("is aborted by the caller's signal", async () => {
    stubFetch(answerOnlyAbort)
    const controller = new AbortController()
    const asked = ask(controller.signal)

    controller.abort()

    expect(await asked).toBe('aborted')
  })
})

describe.each([
  { name: 'saveFilterWords', send: saveFilterWords },
  { name: 'previewFilterWords', send: previewFilterWords },
])('$name', ({ send }) => {
  it("answers a 422 with the backend's rule and the entry it points at", async () => {
    stubFetch(() =>
      answer(422, {
        detail: [{ type: 'word_blank', loc: ['body', 'words', 1], msg: 'A word cannot be blank' }],
      }),
    )

    expect(await send(TOKEN, ['sales', ' '])).toEqual({
      kind: 'refused',
      message: 'A word cannot be blank',
      at: ['words', 1],
    })
  })

  it('is unavailable for a 422 that names no rule', async () => {
    stubFetch(() => answer(422, { detail: 'no' }))

    expect(await send(TOKEN, ['sales'])).toBe('unavailable')
  })
})

describe('previewFilterWords', () => {
  it('is busy for the 503 that says too many lists are being checked, and no other', async () => {
    const busy = { detail: 'Too many lists are being checked; try again in a moment' }
    stubFetch(() => answer(503, busy))
    expect(await previewFilterWords(TOKEN, ['sales'])).toBe('busy')

    for (const body of [{ detail: 'down' }, {}, null, 'not json']) {
      stubFetch(() => answer(503, body))
      expect(await previewFilterWords(TOKEN, ['sales'])).toBe('unavailable')
    }
  })
})
