import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  failed,
  isFinal,
  RELOAD,
  request,
  SIGN_IN_AGAIN,
  whyNot,
} from './request.ts'

const TOKEN = 'header.payload.signature'
const LIMIT_MS = 5_000

const getToken = () => Promise.resolve(TOKEN)
const never = () => new Promise<never>(() => {})
const lost = () => Promise.reject(new TypeError('no connection'))

// Stands in for fetch, and is told of each request as it is sent.
function reply(answer: (init: RequestInit) => Promise<Response>) {
  const fetchMock = vi.fn((_url: string, init: RequestInit) => answer(init))
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const answers = (status: number, body: string | null = '"yes"') => reply(async () => new Response(body, { status }))

// What a client makes of an answer: the body of a 200, and nothing of any other.
const read = (status: number, body: unknown) => (status === 200 ? { body } : null)

const aRead = { getToken, path: '/things', read } as const
const aChange = { getToken, path: '/things', method: 'PUT', json: { a: 1 }, read } as const

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('request', () => {
  it('sends the token, and gives what the client made of the answer', async () => {
    const fetchMock = answers(200, '{"a":1}')

    expect(await request(aRead)).toEqual({ body: { a: 1 } })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/things')
    expect(init?.method).toBe('GET')
    expect(init?.headers).toEqual({ Authorization: `Bearer ${TOKEN}` })
    expect(init?.body).toBeUndefined()
  })

  it('sends a body as JSON', async () => {
    const fetchMock = answers(200)

    await request(aChange)
    const init = fetchMock.mock.calls[0]?.[1]
    expect(init?.method).toBe('PUT')
    expect(init?.headers).toEqual({
      Authorization: `Bearer ${TOKEN}`,
      'Content-Type': 'application/json',
    })
    expect(init?.body).toBe('{"a":1}')
  })

  it('sends a PDF as it is', async () => {
    const fetchMock = answers(200)
    const pdf = new Blob(['%PDF-1.7'])

    await request({ getToken, path: '/things', method: 'PUT', pdf, read })
    const init = fetchMock.mock.calls[0]?.[1]
    expect(init?.headers).toEqual({
      Authorization: `Bearer ${TOKEN}`,
      'Content-Type': 'application/pdf',
    })
    expect(init?.body).toBe(pdf)
  })

  it('sends no token for a route that needs none', async () => {
    const fetchMock = answers(200)

    expect(await request({ ...aRead, getToken: null })).toEqual({ body: 'yes' })
    expect(fetchMock.mock.calls[0]?.[1]?.headers).toEqual({})
  })

  it('hands the client an undefined body for an answer that is not JSON', async () => {
    answers(200, '<html>')
    expect(await request(aRead)).toEqual({ body: undefined })
  })

  it.each([aRead, aChange])('is signed out with no token, and sends nothing', async (asked) => {
    const fetchMock = answers(200)

    expect(await request({ ...asked, getToken: () => Promise.resolve(null) })).toBe('signed-out')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it.each([
    ['JSON', '{"detail":"sign-in required"}'],
    ['a page', '<html>'],
  ])('is signed out by a 401 whose body is %s', async (_name, body) => {
    answers(401, body)
    expect(await request(aRead)).toBe('signed-out')
    expect(await request(aChange)).toBe('signed-out')
  })

  it.each<[string, () => void]>([
    ['had no answer', () => reply(lost)],
    ['met a fault of the service', () => answers(500)],
    ['had an answer the client can make nothing of', () => answers(400)],
    [
      'lost its answer half way',
      () =>
        reply(async () => {
          const body = new ReadableStream({
            start: (stream) => {
              stream.error(new TypeError('gone'))
            },
          })
          return new Response(body, { status: 200 })
        }),
    ],
  ])('says of a change that %s that it may have been made, and of a read that nothing was', async (_name, stub) => {
    stub()
    expect(await request(aChange)).toBe('unknown')
    expect(await request({ ...aChange, method: 'POST', onlyReads: true })).toBe('not-sent')
    expect(await request(aRead)).toBe('not-sent')
  })

  it('says that the page is too old of a read that succeeded with a body its client cannot read', async () => {
    answers(200, '{"status":"new"}')
    const newer = { read: () => null }

    expect(await request({ ...aRead, ...newer })).toBe('page-too-old')
    expect(await request({ ...aChange, ...newer, onlyReads: true })).toBe('page-too-old')
    expect(await request({ ...aChange, ...newer })).toBe('unknown')
  })

  it('says of a read answered by a page in the service’s place that it had no answer', async () => {
    answers(200, '<html>')

    expect(await request({ ...aRead, read: () => null })).toBe('not-sent')
  })

  it('says of a change whose token could not be had that it was not sent', async () => {
    const fetchMock = answers(200)

    expect(await request({ ...aChange, getToken: lost })).toBe('not-sent')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('says of a change whose token came too late that it was not sent, and never sends it', async () => {
    vi.useFakeTimers()
    const fetchMock = answers(200)
    const late = () =>
      new Promise<string>((resolve) => {
        setTimeout(resolve, LIMIT_MS + 1, TOKEN)
      })

    const outcome = request({ ...aChange, getToken: late })
    await vi.advanceTimersByTimeAsync(LIMIT_MS + 1)

    expect(await outcome).toBe('not-sent')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it.each([
    ['the usual limit', undefined, LIMIT_MS],
    ['its own limit', 7_000, 7_000],
  ])('gives up at %s though fetch never settles, and cancels it', async (_name, limitMs, after) => {
    vi.useFakeTimers()
    const fetchMock = reply(never)
    const caller = new AbortController()
    let outcome: unknown
    void request({ ...aChange, limitMs, signal: caller.signal }).then((settled) => {
      outcome = settled
    })

    await vi.advanceTimersByTimeAsync(after - 1)
    expect(outcome).toBeUndefined()
    await vi.advanceTimersByTimeAsync(1)
    expect(outcome).toBe('unknown')
    expect(fetchMock.mock.calls[0]?.[1]?.signal?.aborted).toBe(true)
    expect(caller.signal.aborted).toBe(false)
  })

  it("leaves no timer once it has settled", async () => {
    vi.useFakeTimers()
    answers(200)
    await request(aRead)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('is aborted as soon as the caller aborts, though fetch never settles, and cancels it', async () => {
    const fetchMock = reply(never)
    const caller = new AbortController()
    const outcome = request({ ...aChange, signal: caller.signal })
    await vi.waitFor(() => {
      expect(fetchMock).toHaveBeenCalled()
    })

    caller.abort()

    expect(await outcome).toBe('aborted')
    expect(fetchMock.mock.calls[0]?.[1]?.signal?.aborted).toBe(true)
  })

  it('is aborted, not answered, when the caller aborted before the answer came', async () => {
    const caller = new AbortController()
    reply(async () => {
      caller.abort()
      return new Response('"yes"')
    })
    expect(await request({ ...aRead, signal: caller.signal })).toBe('aborted')
  })

  it('sends nothing for a caller who has already aborted', async () => {
    const asked = vi.fn(getToken)
    expect(await request({ ...aRead, getToken: asked, signal: AbortSignal.abort() })).toBe('aborted')
    expect(asked).not.toHaveBeenCalled()
  })
})

describe('whyNot', () => {
  it('says to sign in or to reload the page where that is the cure, repeats a refusal, and leaves the rest to the panel', () => {
    expect(whyNot('page-too-old', 'Could not load.')).toBe(RELOAD)
    expect(whyNot('signed-out', 'Could not save.')).toBe(SIGN_IN_AGAIN)
    expect(whyNot({ refused: 'Too long.' }, 'Could not save.')).toBe('Too long.')
    expect(whyNot('not-sent', 'Could not save.')).toBe('Could not save.')
    expect(whyNot('unknown', 'Could not tell.')).toBe('Could not tell.')
  })
})

describe('isFinal', () => {
  it.each([
    ['signed-out', true],
    ['page-too-old', true],
    ['not-sent', false],
    ['unknown', false],
    [{ refused: 'Too long.' }, false],
  ] as const)('of %o is %s', (failure, expected) => {
    expect(isFinal(failure)).toBe(expected)
  })
})

describe('failed', () => {
  it.each([
    ['signed-out', true],
    ['not-sent', true],
    ['unknown', true],
    ['page-too-old', true],
    [{ refused: 'Too long.' }, true],
    ['saved', false],
    [{ saved: 1 }, false],
  ] as const)('of %o is %s', (outcome, expected) => {
    expect(failed(outcome)).toBe(expected)
  })
})
