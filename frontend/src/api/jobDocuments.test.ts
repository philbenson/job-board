import { afterEach, describe, expect, it, vi } from 'vitest'
import { documentWith } from '../test/jobDocuments.ts'
import { stubFetch } from '../test/requests.ts'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import { type JobDocument, readJobDocuments } from './jobDocuments.ts'

const read = () => readJobDocuments(signedIn, 7, new AbortController().signal)

const answering = (status: number, body: unknown) =>
  stubFetch(() => Promise.resolve(Response.json(body, { status })))

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('readJobDocuments', () => {
  it('asks for the documents beside one job, and keeps their order', async () => {
    const documents = [
      documentWith({ id: 9, kind: 'resume', about: 'A draft.', written_on: '2026-12-18' }),
      documentWith({ id: 3 }),
    ]
    const fetchMock = answering(200, documents)

    expect(await read()).toEqual({ kept: documents })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/leads/7/documents')
    expect(init?.headers).toEqual({ Authorization: `Bearer ${TOKEN}` })
  })

  it.each<[string, number, unknown]>([
    ['there is none any more', 200, []],
    ['the job is no longer theirs', 404, { detail: 'no such lead' }],
  ])('finds none where %s', async (_what, status, body) => {
    answering(status, body)

    expect(await read()).toEqual({ kept: [] })
  })

  it('has no answer for a route that is not there', async () => {
    answering(404, { detail: 'Not Found' })

    expect(await read()).toBe('not-sent')
  })

  it.each<[string, Partial<Record<keyof JobDocument, unknown>>]>([
    ['a document with no text', { text: undefined }],
    ['a kind that this page has no words for', { kind: 'drawing' }],
    ['a kind that every object has a field for', { kind: 'constructor' }],
    ['a day that no month has', { written_on: '2026-02-30' }],
  ])('takes %s for an answer that this page is too old to read', async (_what, fields) => {
    answering(200, [documentWith(), { ...documentWith(), ...fields }])

    expect(await read()).toBe('page-too-old')
  })
})
