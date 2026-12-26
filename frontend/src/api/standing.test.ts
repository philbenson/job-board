import { afterEach, describe, expect, it, vi } from 'vitest'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import { markWith } from '../test/markAnswers.ts'
import { readStanding } from './standing.ts'

function reply(answer: () => Promise<Response>) {
  const fetchMock = vi.fn((_url: string, _init?: RequestInit) => answer())
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function signal(): AbortSignal {
  return new AbortController().signal
}

function json(status: number, body: unknown): () => Promise<Response> {
  return () => Promise.resolve(Response.json(body, { status }))
}

const MARK = markWith()

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('readStanding', () => {
  it('asks for one lead, and gives its mark and its star', async () => {
    const fetchMock = reply(json(200, { mark: MARK, starred: true }))

    expect(await readStanding(signedIn, 7, signal())).toEqual({ mark: MARK, starred: true })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/leads/7/standing')
    expect(init?.headers).toEqual({ Authorization: `Bearer ${TOKEN}` })
  })

  it('gives a lead with no mark and no star', async () => {
    reply(json(200, { mark: null, starred: false }))

    expect(await readStanding(signedIn, 7, signal())).toEqual({ mark: null, starred: false })
  })

  it('takes a posting that is no lead of theirs as one with nothing on it', async () => {
    reply(json(404, { detail: 'no such lead' }))

    expect(await readStanding(signedIn, 7, signal())).toEqual({ mark: null, starred: false })
  })

  it.each<[string, () => Promise<Response>]>([
    ['a route that is not there', json(404, { detail: 'Not Found' })],
    ['a failure with the right body', json(500, { mark: null, starred: false })],
    ['a body that is not JSON', () => Promise.resolve(new Response('<html>'))],
    ['no connection', () => Promise.reject(new TypeError('no connection'))],
  ])('has no answer for %s', async (_name, answer) => {
    reply(answer)

    expect(await readStanding(signedIn, 7, signal())).toBe('not-sent')
  })

  it.each<[string, () => Promise<Response>]>([
    ['a mark outside the contract', json(200, { mark: { ...MARK, kind: 'other' }, starred: true })],
    ['no mark named', json(200, { starred: true })],
    ['a star outside the contract', json(200, { mark: null, starred: 'yes' })],
  ])('says that the page is too old for %s', async (_name, answer) => {
    reply(answer)

    expect(await readStanding(signedIn, 7, signal())).toBe('page-too-old')
  })
})
