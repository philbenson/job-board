import { afterEach, describe, expect, it, vi } from 'vitest'
import { FULL_NOTE, jobNoteWith } from '../test/jobNotes.ts'
import { stubFetch } from '../test/requests.ts'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import { type JobNote, readJobNote, writeJobNote } from './jobNotes.ts'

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

describe('writeJobNote', () => {
  const write = (note: JobNote) => writeJobNote(signedIn, 7, note, new AbortController().signal)

  it('puts the whole note in the place of the one there was', async () => {
    const fetchMock = answering(200, FULL_NOTE)

    expect(await write(FULL_NOTE)).toEqual({ kept: FULL_NOTE })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/leads/7/note')
    expect(init?.method).toBe('PUT')
    expect(JSON.parse(String(init?.body))).toEqual(FULL_NOTE)
  })

  it('keeps nothing once every part is empty', async () => {
    answering(200, jobNoteWith())

    expect(await write(jobNoteWith())).toEqual({ kept: null })
  })

  it('says that nothing was saved beside a job that is no longer theirs', async () => {
    answering(404, { detail: 'no such lead' })

    expect(await write(FULL_NOTE)).toEqual({
      refused: 'That was not saved: this job is no longer among your leads.',
    })
  })

  it('gives each refusal by the path of its field', async () => {
    answering(422, {
      detail: [
        { loc: ['body', 'further_links', 1, 'url'], msg: 'An address cannot be blank', type: 'x' },
        { loc: ['body'], msg: 'The low end is above the high end', type: 'x' },
      ],
    })

    expect(await write(FULL_NOTE)).toEqual({
      refused: 'An address cannot be blank.',
      fields: {
        'further_links.1.url': 'An address cannot be blank.',
        '': 'The low end is above the high end.',
      },
    })
  })

  it('cannot tell what came of one whose answer it cannot read', async () => {
    answering(200, { note: 'Met the crew.' })

    expect(await write(FULL_NOTE)).toBe('unknown')
  })
})
