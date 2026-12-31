import { afterEach, describe, expect, it, vi } from 'vitest'
import { documentWith, LETTER } from '../test/jobDocuments.ts'
import { stubFetch } from '../test/requests.ts'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import {
  addJobDocument,
  type JobDocument,
  readJobDocuments,
  removeJobDocument,
  replaceJobDocument,
} from './jobDocuments.ts'

const { signal } = new AbortController()
const read = () => readJobDocuments(signedIn, 7, signal)
const NOT_THERE = { detail: 'no such document' }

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

describe.each([
  ['addJobDocument', () => addJobDocument(signedIn, 7, LETTER, signal), 'POST', '', 201],
  ['replaceJobDocument', () => replaceJobDocument(signedIn, 7, 3, LETTER, signal), 'PUT', '/3', 200],
] as const)('%s', (_name, write, method, path, made) => {
  it('sends all that the document says, and gives it as it is kept', async () => {
    const fetchMock = answering(made, documentWith())

    expect(await write()).toEqual({ document: documentWith() })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe(`/api/leads/7/documents${path}`)
    expect(init?.method).toBe(method)
    expect(JSON.parse(String(init?.body))).toEqual(LETTER)
  })

  it('gives each refusal by its field', async () => {
    answering(422, {
      detail: [
        { loc: ['body', 'title'], msg: 'a title cannot be blank', type: 'x' },
        { loc: ['body', 'text'], msg: 'a document cannot be blank', type: 'x' },
      ],
    })

    expect(await write()).toEqual({
      refused: 'a title cannot be blank.',
      fields: { title: 'a title cannot be blank.', text: 'a document cannot be blank.' },
    })
  })

  it('cannot tell what came of one whose answer it cannot read', async () => {
    answering(made, { ...documentWith(), text: undefined })

    expect(await write()).toBe('unknown')
  })
})

describe('addJobDocument', () => {
  it.each<[string, number, string, string]>([
    [
      'the job has all it can hold',
      409,
      'This job has 20 documents, the most it can hold. Remove one to add another.',
      'This job has 20 documents, the most it can hold. Remove one to add another.',
    ],
    [
      'the job is no longer theirs',
      404,
      'no such lead',
      'That was not saved: this job is no longer among your leads.',
    ],
  ])('says that nothing was added where %s', async (_why, status, detail, refused) => {
    answering(status, { detail })

    expect(await addJobDocument(signedIn, 7, LETTER, signal)).toEqual({ refused })
  })
})

describe('replaceJobDocument', () => {
  it('says that nothing was saved of a document that has gone', async () => {
    answering(404, NOT_THERE)

    expect(await replaceJobDocument(signedIn, 7, 3, LETTER, signal)).toEqual({
      refused:
        'Nothing was saved: this document is not there any more. To keep what you typed, copy it and add a document with it.',
    })
  })
})

describe('removeJobDocument', () => {
  const remove = () => removeJobDocument(signedIn, 7, 3, signal)

  it.each([
    ['was there', () => new Response(null, { status: 204 })],
    ['had gone already', () => Response.json(NOT_THERE, { status: 404 })],
  ])('removes one that %s', async (_how, answer) => {
    const fetchMock = stubFetch(() => Promise.resolve(answer()))

    expect(await remove()).toBe('removed')
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/leads/7/documents/3')
    expect(init?.method).toBe('DELETE')
  })

  it('cannot tell what came of one for which the route was not there', async () => {
    answering(404, { detail: 'Not Found' })

    expect(await remove()).toBe('unknown')
  })
})
