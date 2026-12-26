import { afterEach, describe, expect, it, vi } from 'vitest'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import { linkWith, linksAnswer, openLink } from '../test/linkAnswers.ts'
import { type Link, addLink, readLinks, removeLink } from './links.ts'

const ADDRESS = 'https://job-boards.greenhouse.io/ottermere/jobs/1001'
const BEARER = { Authorization: `Bearer ${TOKEN}` }

function reply(answer: () => Promise<Response>) {
  const fetchMock = vi.fn((_url: string, _init?: RequestInit) => answer())
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function signal(): AbortSignal {
  return new AbortController().signal
}

function text(status: number, body: string): () => Promise<Response> {
  return () => Promise.resolve(new Response(body, { status }))
}

const down = () => Promise.reject(new TypeError('no connection'))

afterEach(() => {
  vi.unstubAllGlobals()
})

const RATED = { scoring: 'scored', score: 2, reason: 'Asks for welding.', fit: 35 } as const

// An answer listing one open job, with any field of its posting replaced or, when undefined, left out.
function listing(posting: Record<string, unknown>): () => Promise<Response> {
  return () => linksAnswer(200, { links: [openLink(posting)] })
}

describe('readLinks', () => {
  it("gives the person's links in the order the service sent them", async () => {
    const links = [openLink(), linkWith({ id: 3, source: 'lever', external_id: 'abc' })]
    const fetchMock = reply(() => linksAnswer(200, { links }))

    expect(await readLinks(signedIn, signal())).toEqual({ links })
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/links')
    expect(fetchMock.mock.calls[0]?.[1]?.headers).toEqual(BEARER)
  })

  it.each([
    ['with a fit', RATED],
    ['rated before a fit was asked for', { ...RATED, fit: null }],
    ['whose score could not be read', { scoring: 'unreadable' }],
  ] as const)('gives a job %s', async (_name, posting) => {
    const links = [openLink(posting)]
    reply(() => linksAnswer(200, { links }))

    expect(await readLinks(signedIn, signal())).toEqual({ links })
  })

  it.each<[string, () => Promise<Response>]>([
    ['another status', () => linksAnswer(500, { detail: 'no' })],
    ['a body that is not JSON', text(200, '<html>')],
    ['no connection', down],
  ])('takes %s as no answer', async (_name, answer) => {
    reply(answer)

    expect(await readLinks(signedIn, signal())).toBe('not-sent')
  })

  it.each<[string, () => Promise<Response>]>([
    ['a body without links', text(200, '{}')],
    ['a link with an unknown state', text(200, JSON.stringify({ links: [{ ...linkWith(), state: 'lost' }] }))],
    ['a link with an unknown source', text(200, JSON.stringify({ links: [{ ...linkWith(), source: 'other' }] }))],
    ['an open link without its posting', () => linksAnswer(200, { links: [linkWith({ state: 'open' })] })],
    ['a waiting link with a posting', () => linksAnswer(200, { links: [{ ...openLink(), state: 'waiting' }] })],
    [
      'a posting with an unknown scoring',
      () => linksAnswer(200, { links: [openLink({ scoring: 'maybe' as 'scored' })] }),
    ],
    ['a scored job without its score', listing({ ...RATED, score: undefined })],
    ['a scored job with a null score', listing({ ...RATED, score: null })],
    ['a scored job without its reason', listing({ ...RATED, reason: null })],
    ['a scored job without its fit', listing({ ...RATED, fit: undefined })],
    ['a score off the scale', listing({ ...RATED, score: 6 })],
    ['a fit off the scale', listing({ ...RATED, fit: 101 })],
    ['a score for a job not scored yet', listing({ ...RATED, scoring: 'not_yet' })],
    ['a fit for a job whose score could not be read', listing({ scoring: 'unreadable', fit: 35 })],
  ])('says that the page is too old for %s', async (_name, answer) => {
    reply(answer)

    expect(await readLinks(signedIn, signal())).toBe('page-too-old')
  })
})

describe('addLink', () => {
  it.each([
    [201, true],
    [200, false],
  ])('gives the link for a %i, and whether it is new', async (status, added) => {
    const link: Link = linkWith()
    const fetchMock = reply(() => linksAnswer(status, link))

    expect(await addLink(signedIn, ADDRESS, signal())).toEqual({ link, added })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/links')
    expect(init?.method).toBe('POST')
    expect(init?.headers).toEqual({ ...BEARER, 'Content-Type': 'application/json' })
    expect(init?.body).toBe(JSON.stringify({ address: ADDRESS }))
  })

  it.each([
    [422, 'not-a-job-address', { unfit: true }],
    [409, 'too-many-links', {}],
    [429, 'too-many-today', {}],
  ] as const)("gives the sentence of the service's %i, and whether the address is why", async (status, reason, why) => {
    reply(() => linksAnswer(status, { detail: 'A sentence.', reason }))

    expect(await addLink(signedIn, ADDRESS, signal())).toEqual({
      refused: 'A sentence.',
      ...why,
    })
  })

  it.each<[string, () => Promise<Response>]>([
    ['another status', () => linksAnswer(500, { detail: 'no' })],
    ['a 422 that is a list of problems', text(422, '{"detail":[{"msg":"no"}]}')],
    ['a 201 that is not a link', text(201, '{}')],
    ['no connection', down],
  ])('takes %s as no answer', async (_name, answer) => {
    reply(answer)

    expect(await addLink(signedIn, ADDRESS, signal())).toBe('unknown')
  })
})

describe('removeLink', () => {
  it('asks for the one link by its id', async () => {
    const fetchMock = reply(() => Promise.resolve(new Response(null, { status: 204 })))

    expect(await removeLink(signedIn, 7, signal())).toBe('removed')
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/links/7')
    expect(fetchMock.mock.calls[0]?.[1]?.method).toBe('DELETE')
    expect(fetchMock.mock.calls[0]?.[1]?.headers).toEqual(BEARER)
  })

  it('takes a link that is already gone as removed', async () => {
    reply(() => linksAnswer(404, { detail: 'no such link' }))

    expect(await removeLink(signedIn, 7, signal())).toBe('removed')
  })

  it.each<[string, () => Promise<Response>]>([
    ['another status', () => linksAnswer(500, { detail: 'no' })],
    ['a 404 for the route itself', () => linksAnswer(404, { detail: 'Not Found' })],
    ['no connection', down],
  ])('takes %s as no answer', async (_name, answer) => {
    reply(answer)

    expect(await removeLink(signedIn, 7, signal())).toBe('unknown')
  })
})
