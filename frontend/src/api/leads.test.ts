import { afterEach, describe, expect, it, vi } from 'vitest'
import { EVERY_LEAD, type LeadsBody, type ListedLead, readLeads } from './leads.ts'

const TOKEN = 'header.payload.signature'

const LEAD = {
  posting_id: 7,
  title: 'Platform Lead',
  company: 'Example Co',
  location: null,
  url: 'https://boards.example.com/jobs/7',
  source: 'greenhouse',
  published_at: null,
  score: 5,
  reason: 'Right on target.',
  scored_at: '2026-09-02T12:00:00Z',
  fit: 92,
  matches: ['Eight years of Go', 'Led a platform team'],
  gaps: ['No Kubernetes'],
  pay_ask: 210_000,
  posted_pay_low: 180_000,
  posted_pay_high: 220_000,
  workplace: 'hybrid',
  rank: 87,
  starred: true,
  quick_apply: true,
  has_brief: true,
  has_resume: false,
  changed_since_rated: false,
} satisfies ListedLead

// A rating made before its details were asked for.
const OLD_LEAD = {
  ...LEAD,
  fit: null,
  matches: null,
  gaps: null,
  pay_ask: null,
  posted_pay_low: null,
  posted_pay_high: null,
  workplace: null,
  rank: 41,
  starred: false,
  quick_apply: null,
  has_brief: false,
  has_resume: true,
  changed_since_rated: false,
} satisfies ListedLead

const LEADS = { leads: [LEAD, OLD_LEAD], total: 3 } satisfies LeadsBody

// A body the contract allows, typed so it changes when the backend's does.
function answer(status: number, body: LeadsBody): Response {
  return answerText(status, JSON.stringify(body))
}

// A body outside the contract, written out on purpose.
function answerText(status: number, text: string): Response {
  return new Response(text, {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function withLead(changes: Record<string, unknown>): Response {
  return answerText(
    200,
    JSON.stringify({ leads: [{ ...LEAD, ...changes }], total: 1 }),
  )
}

// A request that never answers, and fails the way fetch does when aborted.
function answerOnlyAbort(_url: string, init?: RequestInit): Promise<Response> {
  return new Promise<Response>((_resolve, reject) => {
    init?.signal?.addEventListener('abort', () => {
      reject(new DOMException('The request was aborted', 'AbortError'))
    })
  })
}

function stubFetch(reply: (url: string, init?: RequestInit) => Promise<Response>) {
  const fetchMock = vi.fn(reply)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function read() {
  return readLeads(TOKEN, EVERY_LEAD, 0, new AbortController().signal)
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('readLeads', () => {
  it('reads the leads and their total from a 200, sending the token as a bearer token', async () => {
    let init: RequestInit | undefined
    const fetchMock = stubFetch(async (_url, given) => {
      init = given
      return answer(200, LEADS)
    })

    await expect(read()).resolves.toEqual({
      items: [LEAD, OLD_LEAD],
      total: 3,
    })
    expect(fetchMock).toHaveBeenCalledWith('/api/leads/search', expect.anything())
    expect(new Headers(init?.headers).get('Authorization')).toBe(
      `Bearer ${TOKEN}`,
    )
  })

  it.each([
    ['a 401', () => answerText(401, '{"detail": "sign-in required"}')],
    ['a 503', () => answerText(503, '{"detail": "down"}')],
    ['a success code other than 200', () => answer(203, LEADS)],
    ['a body that does not parse', () => answerText(200, 'leads')],
    ['a body that is not an object', () => answerText(200, 'null')],
    ['a body without the total', () => answerText(200, '{"leads": []}')],
    ['a total that is not a whole number', () => answerText(200, '{"leads": [], "total": 1.5}')],
    ['a total below the leads it holds', () => answerText(200, JSON.stringify({ leads: [LEAD], total: 0 }))],
    ['leads that are not a list', () => answerText(200, '{"leads": {}, "total": 0}')],
    ['a lead that is not an object', () => answerText(200, '{"leads": [7], "total": 1}')],
    ['a lead without its rated date', () => withLead({ scored_at: undefined })],
    ['a rated date that is not a date', () => withLead({ scored_at: 'yesterday' })],
    ['a publish date that is not a date', () => withLead({ published_at: 'soon' })],
    ['a score in words', () => withLead({ score: 'five' })],
    ['a score below the scale', () => withLead({ score: 0 })],
    ['a score above the scale', () => withLead({ score: 6 })],
    ['a location that is not text', () => withLead({ location: 7 })],
    ['a title that is not text', () => withLead({ title: null })],
    ['a fit above 100', () => withLead({ fit: 101 })],
    ['a fit that is not a whole number', () => withLead({ fit: 71.5 })],
    ['a lead without its fit', () => withLead({ fit: undefined })],
    ['a lead without its source', () => withLead({ source: undefined })],
    ['a lead without its rank', () => withLead({ rank: undefined })],
    ['a rank that is null', () => withLead({ rank: null })],
    ['a rank below 0', () => withLead({ rank: -1 })],
    ['a lead that does not say whether it is starred', () => withLead({ starred: undefined })],
    ['a star that is neither yes nor no', () => withLead({ starred: 1 })],
    ['a lead that says nothing of its form', () => withLead({ quick_apply: undefined })],
    ['a form that is neither quick, slow nor unknown', () => withLead({ quick_apply: 1 })],
    ['a lead that does not say whether it has a brief', () => withLead({ has_brief: undefined })],
    ['a lead that does not say whether it has a resume', () => withLead({ has_resume: null })],
    ['matches that are not a list', () => withLead({ matches: 'Go' })],
    ['a gap that is not text', () => withLead({ gaps: [7] })],
    ['a pay ask in words', () => withLead({ pay_ask: 'plenty' })],
    ['posted pay that is not a whole number', () => withLead({ posted_pay_low: 1.5 })],
    ['a workplace it does not know', () => withLead({ workplace: 'anywhere' })],
    ['a workplace every object inherits', () => withLead({ workplace: 'toString' })],
  ])('reports unavailable for %s', async (_case, reply) => {
    stubFetch(async () => reply())

    await expect(read()).resolves.toBe('unavailable')
  })

  it('reports unavailable when the request fails', async () => {
    stubFetch(async () => {
      throw new TypeError('Failed to fetch')
    })

    await expect(read()).resolves.toBe('unavailable')
  })

  it('sends what is looked for and where to start in the body, and nothing in the address', async () => {
    const sent: { url: string; body: unknown }[] = []
    stubFetch(async (url, init) => {
      sent.push({ url, body: JSON.parse(String(init?.body)) })
      return answer(200, LEADS)
    })
    const query = { ...EVERY_LEAD, company: 'Ottermere', workplaces: ['remote' as const] }

    await readLeads(TOKEN, query, 100, new AbortController().signal)

    expect(sent).toEqual([{ url: '/api/leads/search', body: { ...query, offset: 100 } }])
  })

  it('reports unavailable when the caller gives the request up', async () => {
    stubFetch(answerOnlyAbort)
    const controller = new AbortController()

    const result = readLeads(TOKEN, EVERY_LEAD, 0, controller.signal)
    controller.abort()

    await expect(result).resolves.toBe('unavailable')
  })
})
