import { afterEach, describe, expect, it, vi } from 'vitest'
import { ownJobAsSaid, ownJobWith } from '../test/ownJobAnswers.ts'
import { stubFetch } from '../test/requests.ts'
import { signedIn } from '../test/signedIn.ts'
import { addOwnJob, correctOwnJob, readOwnJob, readOwnJobs, removeOwnJob } from './ownJobs.ts'

const signal = () => new AbortController().signal

function answers(status: number, body?: unknown) {
  return stubFetch(() =>
    Promise.resolve(new Response(body === undefined ? null : JSON.stringify(body), { status })),
  )
}

const TO_ADD = { title: 'Dock builder', company: 'Ottermere Example' }
const NAMED = { posting_id: 41, ...TO_ADD }

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('readOwnJobs', () => {
  it('asks for the page that starts after those shown, and gives it with the count', async () => {
    const fetchMock = answers(200, { jobs: [ownJobWith()], total: 101 })

    expect(await readOwnJobs(signedIn, 100, signal())).toEqual({
      items: [ownJobWith()],
      total: 101,
    })
    expect(fetchMock.mock.calls[0][0]).toBe('/api/own-jobs?offset=100')
  })

  it.each([
    ['a scoring the page does not know', { ...ownJobWith(), scoring: 'later' }],
    ['a mark the page does not know', { ...ownJobWith(), marked: 'shelved' }],
    ['a day that is none', { ...ownJobWith(), found_at: 'soon' }],
  ])('does not show a job with %s', async (_what, job) => {
    answers(200, { jobs: [job], total: 1 })

    expect(await readOwnJobs(signedIn, 0, signal())).toBe('page-too-old')
  })
})

describe('readOwnJob', () => {
  it('gives the job with every field', async () => {
    const fetchMock = answers(200, ownJobAsSaid())

    expect(await readOwnJob(signedIn, 41, signal())).toEqual({ job: ownJobAsSaid() })
    expect(fetchMock.mock.calls[0][0]).toBe('/api/own-jobs/41')
  })

  it('gives none once the job has gone', async () => {
    answers(404, { detail: 'no such lead' })

    expect(await readOwnJob(signedIn, 41, signal())).toEqual({ job: null })
  })

  it('does not take a route that is not there for a job that has gone', async () => {
    answers(404, { detail: 'Not Found' })

    expect(await readOwnJob(signedIn, 41, signal())).toBe('not-sent')
  })
})

describe('addOwnJob', () => {
  it('sends what was typed and gives what names the job', async () => {
    const fetchMock = answers(201, NAMED)

    expect(await addOwnJob(signedIn, TO_ADD, signal())).toEqual({ job: NAMED })
    const [url, init] = fetchMock.mock.calls[0]
    expect([url, init?.method, JSON.parse(String(init?.body))]).toEqual([
      '/api/own-jobs',
      'POST',
      TO_ADD,
    ])
  })

  it('says that they have the job already, in the words that name the first', async () => {
    const detail = 'You already added this job: Dock builder at Ottermere Example.'
    answers(409, { detail, first: NAMED })

    expect(await addOwnJob(signedIn, TO_ADD, signal())).toEqual({ refused: detail })
  })

  it('names every field that was refused, each with its own rule', async () => {
    answers(422, {
      detail: [
        { loc: ['body', 'title'], msg: 'A title cannot be blank' },
        { loc: ['body', 'url'], msg: 'An address must be a web address' },
        { loc: ['body', 'url'], msg: 'Another rule' },
      ],
    })

    expect(await addOwnJob(signedIn, TO_ADD, signal())).toEqual({
      refused: 'A title cannot be blank.',
      fields: { title: 'A title cannot be blank.', url: 'An address must be a web address.' },
    })
  })
})

describe('correctOwnJob', () => {
  it('sends only what it is given, a null with it', async () => {
    const fetchMock = answers(200, NAMED)

    expect(await correctOwnJob(signedIn, 41, { closed_on: null }, signal())).toEqual({ job: NAMED })
    const [url, init] = fetchMock.mock.calls[0]
    expect([url, init?.method, init?.body]).toEqual([
      '/api/own-jobs/41',
      'PATCH',
      '{"closed_on":null}',
    ])
  })

  it('says that the job was removed, which another save cannot change', async () => {
    answers(404, { detail: 'no such lead' })

    expect(await correctOwnJob(signedIn, 41, { title: 'Pier builder' }, signal())).toEqual({
      refused: 'This job was removed somewhere else, so it can no longer be changed.',
    })
  })
})

describe('removeOwnJob', () => {
  it.each([
    [0, '/api/own-jobs/41'],
    [3, '/api/own-jobs/41?losing=3'],
  ])('says how many updates the person was told would go: %i', async (losing, asked) => {
    const fetchMock = answers(204)

    expect(await removeOwnJob(signedIn, 41, losing, signal())).toBe('removed')
    expect([fetchMock.mock.calls[0][0], fetchMock.mock.calls[0][1]?.method]).toEqual([
      asked,
      'DELETE',
    ])
  })

  it('is removed when it had already gone', async () => {
    answers(404, { detail: 'no such lead' })

    expect(await removeOwnJob(signedIn, 41, 0, signal())).toBe('removed')
  })

  it('gives how many updates would go when that is more than was said', async () => {
    answers(409, { detail: 'Your application to this job has 2 updates.', updates: 2 })

    expect(await removeOwnJob(signedIn, 41, 0, signal())).toEqual({
      refused: 'Your application to this job has 2 updates.',
      updates: 2,
    })
  })
})
