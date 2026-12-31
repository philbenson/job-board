import { afterEach, describe, expect, it, vi } from 'vitest'
import { FULL_NOTE, jobNoteWith } from '../test/jobNotes.ts'
import { stubFetch } from '../test/requests.ts'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import { type JobNote, readJobNote } from './jobNotes.ts'

const read = () => readJobNote(signedIn, 7, new AbortController().signal)

const answering = (status: number, body: unknown) =>
  stubFetch(() => Promise.resolve(Response.json(body, { status })))

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('readJobNote', () => {
  it('asks for what is kept beside one job', async () => {
    const fetchMock = answering(200, FULL_NOTE)

    expect(await read()).toEqual({ kept: FULL_NOTE })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/leads/7/note')
    expect(init?.headers).toEqual({ Authorization: `Bearer ${TOKEN}` })
  })

  it.each<[string, number, unknown]>([
    ['a job beside which nothing is kept any more', 200, jobNoteWith()],
    ['a job that is no longer theirs', 404, { detail: 'no such lead' }],
  ])('keeps nothing for %s', async (_what, status, body) => {
    answering(status, body)

    expect(await read()).toEqual({ kept: null })
  })

  it('has no answer for a route that is not there', async () => {
    answering(404, { detail: 'Not Found' })

    expect(await read()).toBe('not-sent')
  })

  it.each<[string, Partial<Record<keyof JobNote, unknown>>]>([
    ['a part that is not there', { note: undefined }],
    ['a fit past the scale', { own_fit: 6 }],
    ['a rating of words', { workplace_rating: { ...FULL_NOTE.workplace_rating, score: 'good' } }],
    ['a form of another shape', { application_form: { questions: 'Why?' } }],
    ['a day that no month has', { application_form: { ...FULL_NOTE.application_form, read_on: '2026-02-30' } }],
    ['a link with no name', { further_links: [{ url: 'https://example.com' }] }],
  ])('takes %s for an answer that this page is too old to read', async (_what, fields) => {
    answering(200, { ...FULL_NOTE, ...fields })

    expect(await read()).toBe('page-too-old')
  })
})
