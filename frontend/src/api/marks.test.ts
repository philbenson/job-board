import { afterEach, describe, expect, it, vi } from 'vitest'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import {
  leadWith,
  marksAnswer,
  markWith,
  NEWER,
  newerMark,
  undoneAnswer,
  undoRefused,
  updateWith,
} from '../test/markAnswers.ts'
import { stubFetch } from '../test/requests.ts'
import type { Update } from './applicationUpdates.ts'
import { type Mark, markLead, readMarks, undoMark } from './marks.ts'

function signal(): AbortSignal {
  return new AbortController().signal
}

function text(status: number, body: string): () => Promise<Response> {
  return () => Promise.resolve(new Response(body, { status }))
}

const down = () => Promise.reject(new TypeError('no connection'))

// One mark, with any of its fields replaced or, when undefined, left out.
function listing(fields: Partial<Record<keyof Mark, unknown>>): () => Promise<Response> {
  return text(200, JSON.stringify({ marks: [{ ...markWith(), ...fields }], total: 1 }))
}

function listingUpdate(fields: Partial<Record<keyof Update, unknown>>): () => Promise<Response> {
  return listing({ updates: [{ ...updateWith(), ...fields }] })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('readMarks', () => {
  it('asks for one kind from a place in the list, and gives the marks in the order sent', async () => {
    const marks = [
      markWith({ posting_id: 9, kind: 'passed', reason: 'Too junior.' }),
      markWith({ posting_id: 3, still_open: false, updates: [updateWith(), updateWith({ note: 'x' })] }),
      markWith({ posting_id: 4, happened_on: '2026-11-02' }),
    ]
    const fetchMock = stubFetch(() => marksAnswer(200, { marks, total: 40 }))

    expect(await readMarks(signedIn, 'passed', 20, signal())).toEqual({ items: marks, total: 40 })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/marks?kind=passed&offset=20')
    expect(init?.headers).toEqual({ Authorization: `Bearer ${TOKEN}` })
  })

  it.each<[string, () => Promise<Response>]>([
    ['another status', () => marksAnswer(500, { detail: 'no' })],
    ['a body that is not JSON', text(200, '<html>')],
    ['no connection', down],
  ])('has no answer for %s', async (_name, answer) => {
    stubFetch(answer)

    expect(await readMarks(signedIn, 'applied', 0, signal())).toBe('not-sent')
  })

  it.each<[string, () => Promise<Response>]>([
    ['a body that is null', text(200, 'null')],
    ['a body without marks', text(200, '{"total": 0}')],
    ['a body without a count', text(200, '{"marks": []}')],
    ['a count that is no whole number', text(200, '{"marks": [], "total": 1.5}')],
    ['a mark of another kind', listing({ kind: 'saved' })],
    ['a mark of a kind every object has', listing({ kind: 'toString' })],
    ['a mark without its posting', listing({ posting_id: undefined })],
    ['a reason that is not text', listing({ reason: 5 })],
    ['a time that is none', listing({ marked_at: 'today' })],
    ['a mark that does not say whether it has a day', listing({ happened_on: undefined })],
    ['a mark on a day with a time', listing({ happened_on: '2026-11-02T00:00:00Z' })],
    ['a mark that does not say whether it has a note', listing({ noted: undefined })],
    ['a mark that does not say whether it has documents', listing({ keeps_documents: undefined })],
    ['a reason to weigh it that is not text', listing({ still_weighing: 1 })],
    ['a fit of the person’s own above the scale', listing({ own_fit: 6 })],
    ['a mark that does not say whether it is still open', listing({ still_open: undefined })],
    ['a mark that does not say whether it has a brief', listing({ has_brief: undefined })],
    ['a mark that does not say whether it has a resume', listing({ has_resume: null })],
    ['a lead outside the contract', listing({ lead: { ...leadWith(), title: null } })],
    ['a mark without its updates', listing({ updates: undefined })],
    ['an update at no stage there is', listingUpdate({ stage: 'saved' })],
    ['an update without its number', listingUpdate({ id: undefined })],
    ['an update on a day with a time', listingUpdate({ happened_on: '2026-12-18T00:00:00Z' })],
    ['an update on a day no month has', listingUpdate({ happened_on: '2026-02-30' })],
    ['an update without its note', listingUpdate({ note: undefined })],
    ['an update without when it was written', listingUpdate({ written_at: undefined })],
  ])('says that the page is too old for %s', async (_name, answer) => {
    stubFetch(answer)

    expect(await readMarks(signedIn, 'applied', 0, signal())).toBe('page-too-old')
  })
})

describe('markLead', () => {
  it('sends the mark to its posting, and gives the one the service answered', async () => {
    const made = markWith({ posting_id: 12, kind: 'passed', reason: 'Too junior.' })
    const fetchMock = stubFetch(() => marksAnswer(200, made))
    const toMake = { kind: 'passed', reason: 'Too junior.' } as const

    expect(await markLead(signedIn, 7, toMake, signal())).toEqual({ mark: made })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/marks/7')
    expect(init?.method).toBe('PUT')
    expect(JSON.parse(String(init?.body))).toEqual(toMake)
    expect(new Headers(init?.headers).get('Authorization')).toBe(`Bearer ${TOKEN}`)
  })

  it("gives the service's sentence when the job has another mark", async () => {
    const detail = 'You already passed on this job. Undo that first to mark it as applied.'
    stubFetch(() => marksAnswer(409, { detail, marked: 'passed' }))

    expect(await markLead(signedIn, 7, { kind: 'applied' }, signal())).toEqual({
      refused: detail,
      other: 'passed',
    })
  })

  it("gives the service's rule, as a sentence, when it refuses the reason", async () => {
    const msg = 'A reason cannot contain control characters'
    stubFetch(text(422, JSON.stringify({ detail: [{ msg, loc: ['body', 'reason'] }] })))

    expect(await markLead(signedIn, 7, { kind: 'passed', reason: 'x' }, signal())).toEqual({
      refused: `${msg}.`,
      unfit: true,
    })
  })

  it('is refused, and says why, on a lead that has gone', async () => {
    stubFetch(() => marksAnswer(404, { detail: 'no such lead' }))

    expect(await markLead(signedIn, 7, { kind: 'applied' }, signal())).toEqual({
      refused: 'That was not saved: this job is no longer among your leads.',
    })
  })

  it.each<[string, () => Promise<Response>]>([
    ['a route that is not there', () => marksAnswer(404, { detail: 'Not Found' })],
    ['a refusal with no sentence', text(409, '{}')],
    ['a refused body with no rule', text(422, '{"detail": []}')],
    ['a mark outside the contract', text(200, '{}')],
    ['a body that is not JSON', text(200, '<html>')],
    ['no connection', down],
  ])('has no answer for %s', async (_name, answer) => {
    stubFetch(answer)

    expect(await markLead(signedIn, 7, { kind: 'applied' }, signal())).toBe('unknown')
  })
})

describe('undoMark', () => {
  // As the service writes a time that is not in UTC, whose + means a space in a query.
  const MARK = { posting_id: 7, marked_at: '2026-11-07T12:00:00.123456+01:00' }
  const URL_OF_MARK = '/api/marks/7?marked_at=2026-11-07T12%3A00%3A00.123456%2B01%3A00'

  it('takes back the mark the person was shown, by when it was made', async () => {
    const fetchMock = stubFetch(undoneAnswer)

    expect(await undoMark(signedIn, MARK, signal())).toBe('undone')
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe(URL_OF_MARK)
    expect(init?.method).toBe('DELETE')
    expect(init?.headers).toEqual({ Authorization: `Bearer ${TOKEN}` })
  })

  it('says how many updates the person was told would go, when there are any', async () => {
    const fetchMock = stubFetch(undoneAnswer)

    expect(await undoMark(signedIn, MARK, signal(), 2)).toBe('undone')
    expect(fetchMock.mock.calls[0]?.[0]).toBe(`${URL_OF_MARK}&losing=2`)
  })

  it('gives the sentence and the count when more would go than that', async () => {
    stubFetch(() => undoRefused(3))

    expect(await undoMark(signedIn, MARK, signal(), 2)).toEqual({
      refused: 'This application has 3 updates.',
      updates: 3,
    })
  })

  it('gives the sentence and the kind when a newer mark is there', async () => {
    stubFetch(() => newerMark('passed'))

    expect(await undoMark(signedIn, MARK, signal())).toEqual({
      refused: NEWER.passed,
      newer: 'passed',
    })
  })

  it('is undone when the mark had already gone', async () => {
    stubFetch(() => marksAnswer(404, { detail: 'no such mark' }))

    expect(await undoMark(signedIn, MARK, signal())).toBe('undone')
  })

  it.each<[string, () => Promise<Response>]>([
    ['a route that is not there', () => marksAnswer(404, { detail: 'Not Found' })],
    ['a 404 that is not JSON', text(404, '<html>')],
    ['another status', () => marksAnswer(500, { detail: 'no' })],
    ['a refusal that does not say how many', () => marksAnswer(409, { detail: 'no' })],
    ['a mark of a kind it does not know', () => Promise.resolve(Response.json({ detail: 'no', marked: 'kept' }, { status: 409 }))],
    ['a mark of a kind every object inherits', () => Promise.resolve(Response.json({ detail: 'no', marked: 'toString' }, { status: 409 }))],
    ['a refusal that is not JSON', text(409, '<html>')],
    ['no connection', down],
  ])('has no answer for %s', async (_name, answer) => {
    stubFetch(answer)

    expect(await undoMark(signedIn, MARK, signal())).toBe('unknown')
  })
})
