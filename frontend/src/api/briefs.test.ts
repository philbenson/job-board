import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  briefAnswer,
  briefOfJobWith,
  stubBriefService,
  thrownAway,
  writtenBriefWith,
} from '../test/briefAnswers.ts'
import { type BriefOfJob, fetchBrief, throwBriefAway, writeBrief } from './briefs.ts'

const TOKEN = 'header.payload.signature'
const NOT_RATED = 'This job is no longer among those rated for you.'

describe('the routes of a brief', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('reads the brief of the job with the token, and gives it as the service does', async () => {
    const body = briefOfJobWith({
      brief: writtenBriefWith(),
      failure: 'declined',
      left: 0,
      next_at: '2026-12-25T15:00:00Z',
    })
    const service = stubBriefService({ read: [() => briefAnswer(200, body)] })

    expect(await fetchBrief(TOKEN, 7)).toEqual({ kind: 'stands', of: body })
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
  ])('reads %s as no answer', async (_what, fields) => {
    const body = { ...briefOfJobWith(), ...fields } as BriefOfJob
    stubBriefService({ read: [() => briefAnswer(200, body)] })

    expect(await fetchBrief(TOKEN, 7)).toBe('unavailable')
  })

  it('asks for a brief about the job, and gives it as being written', async () => {
    const body = briefOfJobWith({ running: true, left: 9 })
    const service = stubBriefService({ write: [() => briefAnswer(202, body)] })

    expect(await writeBrief(TOKEN, 7)).toEqual({ kind: 'stands', of: body })
    expect(service.asked).toEqual(['POST 7/brief'])
  })

  it.each([
    [404, 'no such lead', NOT_RATED],
    [409, 'Your last brief is still being written; wait for it to finish', 'Your last brief is still being written; wait for it to finish'],
    [429, 'You can ask for the next in 5 minutes.', 'You can ask for the next in 5 minutes.'],
  ])('says why a brief was refused with a %i', async (status, detail, message) => {
    stubBriefService({ write: [() => briefAnswer(status, { detail })] })

    expect(await writeBrief(TOKEN, 7)).toEqual({ kind: 'refused', message })
  })

  it('says of a job that is not rated any longer that it is not', async () => {
    stubBriefService({ read: [() => briefAnswer(404, { detail: 'no such lead' })] })

    expect(await fetchBrief(TOKEN, 7)).toEqual({ kind: 'refused', message: NOT_RATED })
  })

  it('throws the brief that it names away', async () => {
    const service = stubBriefService({ remove: [thrownAway] })

    expect(await throwBriefAway(TOKEN, 7, 12)).toBe('thrown-away')
    expect(service.asked).toEqual(['DELETE 7/brief?brief=12'])
  })

  it('says why one was not thrown away', async () => {
    const detail = 'A newer brief about this job was written since, so nothing was thrown away'
    stubBriefService({ remove: [() => briefAnswer(409, { detail })] })

    expect(await throwBriefAway(TOKEN, 7, 12)).toEqual({ kind: 'refused', message: detail })
  })

  it.each([
    ['reading', fetchBrief],
    ['asking for', writeBrief],
    ['throwing away', (token: string, postingId: number) => throwBriefAway(token, postingId, 12)],
  ])('takes any other answer to %s one, and a request that failed, as none', async (_what, ask) => {
    const bad = [
      () => briefAnswer(500, { detail: 'Internal Server Error' }),
      () => briefAnswer(404, { detail: 'Not Found' }),
      () => Promise.reject(new TypeError('Failed to fetch')),
    ]
    stubBriefService({ read: bad, write: bad, remove: bad })

    for (let time = 0; time < bad.length; time += 1) {
      expect(await ask(TOKEN, 7)).toBe('unavailable')
    }
  })
})
