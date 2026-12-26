import { afterEach, describe, expect, it, vi } from 'vitest'
import type { UpdateToWrite } from '../api/applicationUpdates.ts'
import { markWith, updateWith } from './markAnswers.ts'
import { marksService } from './marksService.ts'

const SAYS: UpdateToWrite = { happened_on: '2026-12-04', stage: 'recruiter-screen', note: null }

async function ask(method: string, path: string, says?: UpdateToWrite): Promise<[number, unknown]> {
  const init = { method, ...(says && { body: JSON.stringify(says) }) }
  const response = await fetch(`/api/marks${path}`, init)
  return [response.status, response.status === 204 ? null : await response.json()]
}

/** The updates of the first application on the list, by number, as a read gives them. */
async function listed(): Promise<number[]> {
  const [, body] = await ask('GET', '?kind=applied&offset=0')
  const { marks } = body as { marks: { updates: { id: number }[] }[] }
  return marks[0]!.updates.map(({ id }) => id)
}

describe('the stand-in for the marks routes', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it.each([
    ['DELETE', '/1?marked_at=2026-11-07T12%3A00%3A00Z', undefined],
    ['POST', '/1/updates', SAYS],
    ['PUT', '/1/updates/3', SAYS],
    ['DELETE', '/1/updates/3', undefined],
    ['POST', '/2/updates', SAYS],
  ])('answers that there is no such application: %s %s', async (method, path, says) => {
    const { remove } = marksService([
      markWith({ posting_id: 1, updates: [updateWith()] }),
      markWith({ posting_id: 2, kind: 'passed' }),
    ])
    remove(1)

    expect(await ask(method, path, says)).toEqual([404, { detail: 'no such mark' }])
  })

  it('answers that there is no such update on an application that is there', async () => {
    marksService([markWith({ posting_id: 1, updates: [updateWith({ id: 3 })] })])

    const none = [404, { detail: 'no such update' }]
    expect(await ask('PUT', '/1/updates/4', SAYS)).toEqual(none)
    expect(await ask('DELETE', '/1/updates/4')).toEqual(none)
    expect(await listed()).toEqual([3])
  })

  it('lists updates by day, then by when each was written, then by number, the latest first', async () => {
    const { update } = marksService([
      markWith({ posting_id: 1, updates: [updateWith({ id: 3, happened_on: '2026-12-09' })] }),
    ])
    await ask('POST', '/1/updates', SAYS)
    expect(await listed()).toEqual([3, 100])

    await ask('PUT', '/1/updates/3', { ...SAYS, happened_on: '2026-12-03' })
    expect(await listed()).toEqual([100, 3])

    const late = '2026-12-18T15:00:00.9Z'
    update(1, [updateWith({ id: 1 }), updateWith({ id: 2 }), updateWith({ id: 4, written_at: late })])
    expect(await listed()).toEqual([4, 2, 1])
  })
})
