import { afterEach, describe, expect, it, vi } from 'vitest'
import { starLead } from './stars.ts'

const TOKEN = 'header.payload.signature'

function reply(answer: () => Promise<Response>) {
  const fetchMock = vi.fn((_url: string, _init?: RequestInit) => answer())
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function signal(): AbortSignal {
  return new AbortController().signal
}

function text(status: number, body: string | null): () => Promise<Response> {
  return () => Promise.resolve(new Response(body, { status }))
}

const down = () => Promise.reject(new TypeError('no connection'))

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('starLead', () => {
  it.each<[string, boolean, string]>([
    ['stars a posting', true, 'PUT'],
    ['takes the star from a posting', false, 'DELETE'],
  ])('%s', async (_name, starred, method) => {
    const fetchMock = reply(text(204, null))
    const asked = signal()

    expect(await starLead(TOKEN, 7, starred, asked)).toBe('saved')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/stars/7')
    expect(init).toEqual({
      method,
      headers: { Authorization: `Bearer ${TOKEN}` },
      signal: asked,
    })
  })

  it.each<[string, () => Promise<Response>, string]>([
    [
      'a posting that is no lead of theirs',
      text(404, '{"detail": "no such lead"}'),
      'That was not saved: this job is no longer among your leads.',
    ],
    [
      'a session that has ended',
      text(401, '{"detail": "sign-in required"}'),
      'The service did not accept your sign-in. Sign in again.',
    ],
    ['a 401 that is not JSON', text(401, '<html>'), 'The service did not accept your sign-in. Sign in again.'],
  ])('is refused, and says why, on %s', async (_name, answer, refused) => {
    reply(answer)

    expect(await starLead(TOKEN, 7, true, signal())).toEqual({ refused })
    expect(await starLead(TOKEN, 7, false, signal())).toEqual({ refused })
  })

  it.each<[string, () => Promise<Response>]>([
    ['a route that is not there', text(404, '{"detail": "Not Found"}')],
    ['a 404 that is not JSON', text(404, '<html>')],
    ['another answer that is no failure', text(200, '{}')],
    ['a failure', text(500, '{"detail": "down"}')],
    ['no connection', down],
  ])('is unavailable on %s', async (_name, answer) => {
    reply(answer)

    expect(await starLead(TOKEN, 7, true, signal())).toBe('unavailable')
    expect(await starLead(TOKEN, 7, false, signal())).toBe('unavailable')
  })
})
