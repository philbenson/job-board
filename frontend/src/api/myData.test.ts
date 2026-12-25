import { afterEach, describe, expect, it, vi } from 'vitest'
import { deleteMyData, type NotDeletedBody } from './myData.ts'

const TOKEN = 'header.payload.signature'
const NOT_YET =
  'Your data is not deleted yet: something of yours was still being saved. Try again, and that finishes it'

function reply(answer: () => Promise<Response>) {
  const fetchMock = vi.fn((_url: string, _init?: RequestInit) => answer())
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function answers(status: number, body: string | null): () => Promise<Response> {
  return () => Promise.resolve(new Response(body, { status }))
}

function deleting() {
  return deleteMyData(TOKEN, new AbortController().signal)
}

describe('deleteMyData', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('asks the service once, as the signed-in person, and says when it is deleted', async () => {
    const fetchMock = reply(answers(204, null))

    expect(await deleting()).toBe('deleted')

    expect(fetchMock).toHaveBeenCalledTimes(1)
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/me')
    expect(init).toMatchObject({
      method: 'DELETE',
      headers: { Authorization: `Bearer ${TOKEN}` },
    })
  })

  it("gives the service's own sentence when it says why nothing is deleted yet", async () => {
    const body = { detail: NOT_YET } satisfies NotDeletedBody
    reply(answers(503, JSON.stringify(body)))

    expect(await deleting()).toEqual({ notDeleted: NOT_YET })
  })

  it.each<[string, () => Promise<Response>]>([
    ['a 200, which the service never gives', answers(200, '{}')],
    ['a refused sign-in', answers(401, '{"detail":"not signed in"}')],
    ['a fault of the service', answers(500, '{"detail":"Internal Server Error"}')],
    ["a host's page in the service's place", answers(503, '<html>')],
    ['a 503 with no sentence', answers(503, '{"detail":[]}')],
    ['a lost connection', () => Promise.reject(new TypeError('no connection'))],
  ])('is unavailable for %s, since the data may be deleted or not', async (_name, answer) => {
    reply(answer)

    expect(await deleting()).toBe('unavailable')
  })
})
