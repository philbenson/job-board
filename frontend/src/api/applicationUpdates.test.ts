import { afterEach, describe, expect, it, vi } from 'vitest'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import { marksAnswer, undoneAnswer, updateWith } from '../test/markAnswers.ts'
import {
  changeUpdates,
  type UpdateChange,
  updatesAfter,
  type UpdateToWrite,
} from './applicationUpdates.ts'

const SAYS: UpdateToWrite = { happened_on: '2026-12-18', stage: 'offer', note: 'By Friday.' }
const ADD: UpdateChange = { do: 'add', says: SAYS }
const CORRECT: UpdateChange = { do: 'correct', id: 3, says: SAYS }
const REMOVE: UpdateChange = { do: 'remove', id: 3 }

function reply(answer: () => Promise<Response>) {
  const fetchMock = vi.fn((_url: string, _init?: RequestInit) => answer())
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function text(status: number, body: string): () => Promise<Response> {
  return () => Promise.resolve(new Response(body, { status }))
}

const down = () => Promise.reject(new TypeError('no connection'))

function send(change: UpdateChange) {
  return changeUpdates(signedIn, 7, change, new AbortController().signal)
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('changeUpdates', () => {
  it.each([
    ['adds an update to', ADD, 201, 'POST', '/api/marks/7/updates'],
    ['corrects an update of', CORRECT, 200, 'PUT', '/api/marks/7/updates/3'],
  ])('%s an application, and gives what the service kept', async (_name, change, status, method, at) => {
    const kept = updateWith(SAYS)
    const fetchMock = reply(() => marksAnswer(status, kept))

    expect(await send(change)).toEqual({ update: kept })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect([init?.method, url]).toEqual([method, at])
    expect(JSON.parse(String(init?.body))).toEqual(SAYS)
    expect(new Headers(init?.headers).get('Authorization')).toBe(`Bearer ${TOKEN}`)
  })

  it('removes an update', async () => {
    const fetchMock = reply(undoneAnswer)

    expect(await send(REMOVE)).toEqual({ removed: 3 })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect([init?.method, url, init?.body]).toEqual(['DELETE', '/api/marks/7/updates/3', undefined])
    expect(init?.headers).toEqual({ Authorization: `Bearer ${TOKEN}` })
  })

  it('has removed an update that had already gone', async () => {
    reply(() => marksAnswer(404, { detail: 'no such update' }))

    expect(await send(REMOVE)).toEqual({ removed: 3 })
  })

  it('has removed nothing from a job that is no longer marked, and says so', async () => {
    reply(() => marksAnswer(404, { detail: 'no such mark' }))

    expect(await send(REMOVE)).toEqual({
      refused: 'This job is no longer marked as one you applied to.',
    })
  })

  it.each([
    ['no such mark', 'This job is no longer marked as one you applied to.'],
    ['no such update', 'This update is no longer there. It was removed somewhere else.'],
  ])('says why nothing was saved on "%s"', async (detail, refused) => {
    reply(() => marksAnswer(404, { detail }))

    expect(await send(CORRECT)).toEqual({ refused })
  })

  it("gives the service's sentence when the application is full, and its rule when a field is refused", async () => {
    const full = 'This application has 50 updates, the most it can hold.'
    reply(() => marksAnswer(409, { detail: full }))
    expect(await send(ADD)).toEqual({ refused: full })

    const msg = 'The day cannot be before January 1, 2000: type the year in full'
    reply(text(422, JSON.stringify({ detail: [{ msg, loc: ['body', 'happened_on'] }] })))
    expect(await send(ADD)).toEqual({ refused: `${msg}.` })
  })

  it.each<[string, UpdateChange, () => Promise<Response>]>([
    ['an update outside the contract', ADD, text(201, JSON.stringify({ ...updateWith(), stage: 'saved' }))],
    ['a route that is not there', ADD, () => marksAnswer(404, { detail: 'Not Found' })],
    ['a route that is not there, removing', REMOVE, () => marksAnswer(404, { detail: 'Not Found' })],
    ['another status', CORRECT, () => marksAnswer(500, { detail: 'no' })],
    ['another status, removing', REMOVE, () => marksAnswer(500, { detail: 'no' })],
    ['a refusal by a name every object has', CORRECT, text(404, '{"detail": "constructor"}')],
    ['a refusal by the name of what every object is made from', CORRECT, text(404, '{"detail": "__proto__"}')],
    ['a refusal by such a name, removing', REMOVE, text(404, '{"detail": "constructor"}')],
    ['a body that is not JSON', ADD, text(201, '<html>')],
    ['no connection', REMOVE, down],
  ])('has no answer for %s', async (_name, change, answer) => {
    reply(answer)

    expect(await send(change)).toBe('unknown')
  })
})

describe('updatesAfter', () => {
  const day = (id: number, happened_on: string, written_at = '2026-12-18T15:00:00Z') =>
    updateWith({ id, happened_on, written_at })

  it("puts an update where the service's list would: by day, then written last, then number", () => {
    const early = '2026-12-18T15:00:00.123Z'
    const late = '2026-12-18T15:00:00.9Z'
    const there = [day(4, '2026-12-20'), day(1, '2026-12-18', late), day(2, '2026-12-18', early)]

    const ids = (update: ReturnType<typeof day>) =>
      updatesAfter(there, { update }).map(({ id }) => id)

    expect(ids(day(9, '2026-12-21'))).toEqual([9, 4, 1, 2])
    expect(ids(day(9, '2026-12-18', '2026-12-18T15:00:01Z'))).toEqual([4, 9, 1, 2])
    expect(ids(day(9, '2026-12-18', early))).toEqual([4, 1, 9, 2])
    expect(ids(day(9, '2026-12-01'))).toEqual([4, 1, 2, 9])
  })

  it('moves a corrected update to its new day, and holds it once', () => {
    const there = [day(4, '2026-12-20'), day(1, '2026-12-18')]

    const after = updatesAfter(there, { update: day(4, '2026-12-01') })

    expect(after.map(({ id }) => id)).toEqual([1, 4])
  })

  it('leaves out the one removed', () => {
    const there = [day(4, '2026-12-20'), day(1, '2026-12-18')]

    expect(updatesAfter(there, { removed: 4 })).toEqual([there[1]])
  })
})
