import { afterEach, describe, expect, it, vi } from 'vitest'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import { starLead } from './stars.ts'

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

    expect(await starLead(signedIn, 7, starred, signal())).toBe('saved')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/stars/7')
    expect(init?.method).toBe(method)
    expect(init?.headers).toEqual({ Authorization: `Bearer ${TOKEN}` })
  })

  it('is refused, and says why, on a posting that is no lead of theirs', async () => {
    const refused = 'That was not saved: this job is no longer among your leads.'
    reply(text(404, '{"detail": "no such lead"}'))

    expect(await starLead(signedIn, 7, true, signal())).toEqual({ refused })
    expect(await starLead(signedIn, 7, false, signal())).toEqual({ refused })
  })

  it.each<[string, () => Promise<Response>]>([
    ['a route that is not there', text(404, '{"detail": "Not Found"}')],
    ['a 404 that is not JSON', text(404, '<html>')],
    ['another answer that is no failure', text(200, '{}')],
    ['a failure', text(500, '{"detail": "down"}')],
    ['no connection', down],
  ])('has no answer for %s', async (_name, answer) => {
    reply(answer)

    expect(await starLead(signedIn, 7, true, signal())).toBe('unknown')
    expect(await starLead(signedIn, 7, false, signal())).toBe('unknown')
  })
})
