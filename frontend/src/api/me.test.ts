import { afterEach, describe, expect, it, vi } from 'vitest'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import { fetchMe, type MeBody } from './me.ts'

const PERSON = { id: 7 } satisfies MeBody

// A body the contract allows, typed so it changes when the backend's does.
function answer(status: number, body: MeBody): Response {
  return answerText(status, JSON.stringify(body))
}

// A body outside the contract, written out on purpose.
function answerText(status: number, text: string): Response {
  return new Response(text, {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('fetchMe', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('reports recognised for a 200 carrying the person id', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => answer(200, PERSON)),
    )

    await expect(fetchMe(signedIn)).resolves.toBe('recognised')
  })

  it.each([
    ['a 503 from the service', () => answerText(503, '{"detail": "down"}')],
    ['an id on an error code', () => answer(500, PERSON)],
    ['a success code other than 200', () => answer(203, PERSON)],
    ['a body that does not parse', () => answerText(200, 'Signed in')],
  ])('has no answer for %s', async (_case, reply) => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => reply()),
    )

    await expect(fetchMe(signedIn)).resolves.toBe('not-sent')
  })

  it.each([
    ['a 200 carrying a refusal', () => answerText(200, '{"detail": "sign-in required"}')],
    ['a 200 whose id is a string', () => answerText(200, '{"id": "7"}')],
    [
      'a 200 whose id is not a whole number',
      () => answerText(200, '{"id": 7.5}'),
    ],
    ['a body that is not an object', () => answerText(200, 'null')],
  ])('says that the page is too old for %s', async (_case, reply) => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => reply()),
    )

    await expect(fetchMe(signedIn)).resolves.toBe('page-too-old')
  })

  it('sends the token as a bearer token through the /api prefix', async () => {
    let init: RequestInit | undefined
    const fetchMock = vi.fn(async (_url: string, given?: RequestInit) => {
      init = given
      return answer(200, PERSON)
    })
    vi.stubGlobal('fetch', fetchMock)

    await fetchMe(signedIn)
    expect(fetchMock).toHaveBeenCalledWith('/api/me', expect.anything())
    expect(new Headers(init?.headers).get('Authorization')).toBe(
      `Bearer ${TOKEN}`,
    )
  })
})
