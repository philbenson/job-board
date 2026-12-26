import { afterEach, describe, expect, it, vi } from 'vitest'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import {
  briefAnswer,
  briefOfJobWith,
  stubBriefService,
  thrownAway,
  writtenBriefWith,
} from '../test/briefAnswers.ts'
import { type BriefOfJob, fetchBrief, throwBriefAway, writeBrief } from './briefs.ts'
import type { GetToken } from './request.ts'

const NOT_RATED = 'This job is no longer among those rated for you.'

describe('the routes of a brief', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('reads the brief of the job with the token, and gives it as the service does', async () => {
    const body = briefOfJobWith({
      brief: writtenBriefWith(),
      last_asked: 13,
      failure: 'declined',
      left: 0,
      next_at: '2026-12-25T15:00:00Z',
    })
    const service = stubBriefService({ read: [() => briefAnswer(200, body)] })

    expect(await fetchBrief(signedIn, 7)).toEqual({ stands: body })
    expect(service.asked).toEqual(['GET 7/brief'])
    expect([...service.tokens]).toEqual([`Bearer ${TOKEN}`])
  })

  it.each([
    ['a failure this page does not know', { failure: 'toString' }],
    ['a count that is none', { left: -1 }],
    ['a fit with no words', { brief: { ...writtenBriefWith(), fits: [{ asked: 'Go', have: 'Go', found_in: 'resume' }] } }],
    ['a fit found somewhere else', { brief: { ...writtenBriefWith(), fits: [{ asked: 'Go', have: 'Go', words: 'Go', found_in: 'web' }] } }],
    ['a gap with nothing to say', { brief: { ...writtenBriefWith(), gaps: [{ asked: 'Go' }] } }],
    ['a question that is no text', { brief: { ...writtenBriefWith(), questions: [7] } }],
    ['a brief of no number', { brief: { ...writtenBriefWith(), id: null } }],
    ['a last one that is no number', { last_asked: '12' }],
    ['a brief of no day', { brief: { ...writtenBriefWith(), posting_read_at: null } }],
  ])('says that the page is too old for %s', async (_what, fields) => {
    const body = { ...briefOfJobWith(), ...fields } as BriefOfJob
    stubBriefService({ read: [() => briefAnswer(200, body)] })

    expect(await fetchBrief(signedIn, 7)).toBe('page-too-old')
  })

  it('asks for a brief about the job, and gives it as being written', async () => {
    const body = briefOfJobWith({ running: true, last_asked: 13, left: 9 })
    const service = stubBriefService({ write: [() => briefAnswer(202, body)] })

    expect(await writeBrief(signedIn, 7)).toEqual({ stands: body })
    expect(service.asked).toEqual(['POST 7/brief'])
  })

  it.each([
    [404, 'no such lead', NOT_RATED],
    [409, 'Your last brief is still being written; wait for it to finish.', 'Your last brief is still being written; wait for it to finish.'],
    [429, 'You can ask for the next in 5 minutes.', 'You can ask for the next in 5 minutes.'],
  ])('says why a brief was refused with a %i', async (status, detail, message) => {
    stubBriefService({ write: [() => briefAnswer(status, { detail })] })

    expect(await writeBrief(signedIn, 7)).toEqual({ refused: message })
  })

  it('says of a job that is not rated any longer that it is not', async () => {
    stubBriefService({ read: [() => briefAnswer(404, { detail: 'no such lead' })] })

    expect(await fetchBrief(signedIn, 7)).toEqual({ refused: NOT_RATED })
  })

  it('throws the brief that it names away', async () => {
    const service = stubBriefService({ remove: [thrownAway] })

    expect(await throwBriefAway(signedIn, 7, 12)).toBe('thrown-away')
    expect(service.asked).toEqual(['DELETE 7/brief?brief=12'])
  })

  it('says why one was not thrown away', async () => {
    const detail = 'A newer brief about this job was written since, so nothing was thrown away.'
    stubBriefService({ remove: [() => briefAnswer(409, { detail })] })

    expect(await throwBriefAway(signedIn, 7, 12)).toEqual({ refused: detail })
  })

  it.each([
    ['reading', 'not-sent', fetchBrief],
    ['asking for', 'unknown', writeBrief],
    ['throwing away', 'unknown', (getToken: GetToken, postingId: number) => throwBriefAway(getToken, postingId, 12)],
  ])('takes any other answer to %s one, and a request that failed, as none', async (_what, outcome, ask) => {
    const bad = [
      () => briefAnswer(500, { detail: 'Internal Server Error' }),
      () => briefAnswer(404, { detail: 'Not Found' }),
      () => Promise.reject(new TypeError('Failed to fetch')),
    ]
    stubBriefService({ read: bad, write: bad, remove: bad })

    for (let time = 0; time < bad.length; time += 1) {
      expect(await ask(signedIn, 7)).toBe(outcome)
    }
  })
})
