import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  leadWith,
  marksAnswer,
  markWith,
  undoneAnswer,
  undoRefused,
  updateWith,
} from '../test/markAnswers.ts'
import type { Update } from './applicationUpdates.ts'
import { type Mark, markLead, readMarks, undoMark } from './marks.ts'

const TOKEN = 'header.payload.signature'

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

// A page of one mark with any of its fields replaced or, when undefined, left out.
function listing(fields: Partial<Record<keyof Mark, unknown>>): () => Promise<Response> {
  return text(200, JSON.stringify({ marks: [{ ...markWith(), ...fields }], total: 1 }))
}

// A page of one mark with one update on it, its fields replaced the same way.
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
      markWith({ posting_id: 3, listed: false, updates: [updateWith(), updateWith({ note: 'x' })] }),
    ]
    const fetchMock = reply(() => marksAnswer(200, { marks, total: 40 }))

    expect(await readMarks(TOKEN, 'passed', 20, signal())).toEqual({ items: marks, total: 40 })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/marks?kind=passed&offset=20')
    expect(init?.headers).toEqual({ Authorization: `Bearer ${TOKEN}` })
  })

  it.each<[string, () => Promise<Response>]>([
    ['another status', () => marksAnswer(500, { detail: 'no' })],
    ['a body that is not JSON', text(200, '<html>')],
    ['a body that is null', text(200, 'null')],
    ['a body without marks', text(200, '{"total": 0}')],
    ['a body without a count', text(200, '{"marks": []}')],
    ['a count that is no whole number', text(200, '{"marks": [], "total": 1.5}')],
    ['a mark of another kind', listing({ kind: 'saved' })],
    ['a mark of a kind every object has', listing({ kind: 'toString' })],
    ['a mark without its posting', listing({ posting_id: undefined })],
    ['a reason that is not text', listing({ reason: 5 })],
    ['a time that is none', listing({ marked_at: 'today' })],
    ['a mark that does not say whether it is listed', listing({ listed: undefined })],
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
    ['no connection', down],
  ])('is unavailable on %s', async (_name, answer) => {
    reply(answer)

    expect(await readMarks(TOKEN, 'applied', 0, signal())).toBe('unavailable')
  })
})

describe('markLead', () => {
  it('sends the mark to its posting, and gives the one the service answered', async () => {
    const made = markWith({ posting_id: 12, kind: 'passed', reason: 'Too junior.' })
    const fetchMock = reply(() => marksAnswer(200, made))
    const toMake = { kind: 'passed', reason: 'Too junior.' } as const

    expect(await markLead(TOKEN, 7, toMake, signal())).toEqual({ mark: made })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/marks/7')
    expect(init?.method).toBe('PUT')
    expect(JSON.parse(String(init?.body))).toEqual(toMake)
    expect(new Headers(init?.headers).get('Authorization')).toBe(`Bearer ${TOKEN}`)
  })

  it("gives the service's sentence when the job has another mark", async () => {
    const detail = 'You already passed on this job. Undo that first to mark it as applied.'
    reply(() => marksAnswer(409, { detail, marked: 'passed' }))

    expect(await markLead(TOKEN, 7, { kind: 'applied' }, signal())).toEqual({ refused: detail })
  })

  it("gives the service's rule, as a sentence, when it refuses the reason", async () => {
    const msg = 'A reason cannot contain control characters'
    reply(text(422, JSON.stringify({ detail: [{ msg, loc: ['body', 'reason'] }] })))

    expect(await markLead(TOKEN, 7, { kind: 'passed', reason: 'x' }, signal())).toEqual({
      refused: `${msg}.`,
    })
  })

  it.each<[string, () => Promise<Response>, string]>([
    [
      'a lead that has gone',
      () => marksAnswer(404, { detail: 'no such lead' }),
      'That was not saved: this job is no longer among your leads.',
    ],
    [
      'a session that has ended',
      () => marksAnswer(401, { detail: 'sign-in required' }),
      'The service did not accept your sign-in. Sign in again.',
    ],
    ['a 401 that is not JSON', text(401, '<html>'), 'The service did not accept your sign-in. Sign in again.'],
  ])('is refused, and says why, on %s', async (_name, answer, refused) => {
    reply(answer)

    expect(await markLead(TOKEN, 7, { kind: 'applied' }, signal())).toEqual({ refused })
  })

  it.each<[string, () => Promise<Response>]>([
    ['a route that is not there', () => marksAnswer(404, { detail: 'Not Found' })],
    ['a refusal with no sentence', text(409, '{}')],
    ['a refused body with no rule', text(422, '{"detail": []}')],
    ['a mark outside the contract', text(200, '{}')],
    ['a body that is not JSON', text(200, '<html>')],
    ['no connection', down],
  ])('is unavailable on %s', async (_name, answer) => {
    reply(answer)

    expect(await markLead(TOKEN, 7, { kind: 'applied' }, signal())).toBe('unavailable')
  })
})

describe('undoMark', () => {
  it('takes back the mark on a posting', async () => {
    const fetchMock = reply(undoneAnswer)

    expect(await undoMark(TOKEN, 7, signal())).toBe('undone')
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/marks/7')
    expect(init?.method).toBe('DELETE')
    expect(init?.headers).toEqual({ Authorization: `Bearer ${TOKEN}` })
  })

  it('says how many updates the person was told would go, when there are any', async () => {
    const fetchMock = reply(undoneAnswer)

    expect(await undoMark(TOKEN, 7, signal(), 2)).toBe('undone')
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/marks/7?losing=2')
  })

  it('gives the sentence and the count when more would go than that', async () => {
    reply(() => undoRefused(3))

    expect(await undoMark(TOKEN, 7, signal(), 2)).toEqual({
      refused: 'This application has 3 updates.',
      updates: 3,
    })
  })

  it.each([
    ['its body', () => marksAnswer(401, { detail: 'sign-in required' })],
    ['one that is not JSON', text(401, '<html>')],
  ])('is refused when the session has ended, whatever the body: %s', async (_name, answer) => {
    reply(answer)

    expect(await undoMark(TOKEN, 7, signal())).toEqual({
      refused: 'The service did not accept your sign-in. Sign in again.',
    })
  })

  it('is undone when the mark had already gone', async () => {
    reply(() => marksAnswer(404, { detail: 'no such mark' }))

    expect(await undoMark(TOKEN, 7, signal())).toBe('undone')
  })

  it.each<[string, () => Promise<Response>]>([
    ['a route that is not there', () => marksAnswer(404, { detail: 'Not Found' })],
    ['a 404 that is not JSON', text(404, '<html>')],
    ['another status', () => marksAnswer(500, { detail: 'no' })],
    ['a refusal that does not say how many', () => marksAnswer(409, { detail: 'no' })],
    ['a refusal that is not JSON', text(409, '<html>')],
    ['no connection', down],
  ])('is unavailable on %s', async (_name, answer) => {
    reply(answer)

    expect(await undoMark(TOKEN, 7, signal())).toBe('unavailable')
  })
})
