import { afterEach, describe, expect, it, vi } from 'vitest'
import { leadsBody } from '../test/listedLeads.ts'
import { NO_RATING } from '../test/markAnswers.ts'
import { stubFetch } from '../test/requests.ts'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import { EVERY_LEAD, type LeadsBody, type ListedLead, readLeads } from './leads.ts'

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
  own_fit: null,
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
  still_weighing: 'The commute.',
  noted: true,
  keeps_documents: true,
  closed_at: null,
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
  still_weighing: null,
  noted: false,
  keeps_documents: false,
  closed_at: '2026-08-01T00:00:00Z',
} satisfies ListedLead

const LEADS = { leads: [LEAD, OLD_LEAD], total: 3, weighing: true } satisfies LeadsBody

function answer(status: number, body: LeadsBody): Response {
  return answerText(status, JSON.stringify(body))
}

// For a body outside the contract.
function answerText(status: number, text: string): Response {
  return new Response(text, {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function withLead(changes: Record<string, unknown>): Response {
  return answerText(
    200,
    JSON.stringify({ leads: [{ ...LEAD, ...changes }], total: 1, weighing: true }),
  )
}

function read() {
  return readLeads(signedIn, EVERY_LEAD, 0, new AbortController().signal)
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
      weighing: true,
    })
    expect(fetchMock).toHaveBeenCalledWith('/api/leads/search', expect.anything())
    expect(new Headers(init?.headers).get('Authorization')).toBe(
      `Bearer ${TOKEN}`,
    )
  })

  it('reads a lead that has no rating, with the fit the person gave it and without', async () => {
    const unrated = { ...LEAD, ...NO_RATING }
    const leads = [unrated, { ...unrated, own_fit: 4 }] satisfies ListedLead[]
    stubFetch(async () => answer(200, leadsBody(leads)))

    await expect(read()).resolves.toEqual({ items: leads, total: 2, weighing: false })
  })

  it.each([
    ['a 503', () => answerText(503, '{"detail": "down"}')],
    ['a success code other than 200', () => answer(203, LEADS)],
    ['a body that does not parse', () => answerText(200, 'leads')],
  ])('has no answer for %s', async (_case, reply) => {
    stubFetch(async () => reply())

    await expect(read()).resolves.toBe('not-sent')
  })

  it.each([
    ['a body that is not an object', () => answerText(200, 'null')],
    ['a body without the total', () => answerText(200, '{"leads": [], "weighing": false}')],
    ['a total that is not a whole number', () => answerText(200, '{"leads": [], "total": 1.5, "weighing": false}')],
    ['a total below the leads it holds', () => answerText(200, JSON.stringify({ leads: [LEAD], total: 0, weighing: true }))],
    ['leads that are not a list', () => answerText(200, '{"leads": {}, "total": 0, "weighing": false}')],
    ['a lead that is not an object', () => answerText(200, '{"leads": [7], "total": 1, "weighing": false}')],
    ['a body that does not say whether they weigh a job', () => answerText(200, '{"leads": [], "total": 0}')],
    ['a lead without its rated date', () => withLead({ scored_at: undefined })],
    ['a rated date that is not a date', () => withLead({ scored_at: 'yesterday' })],
    ['a publish date that is not a date', () => withLead({ published_at: 'soon' })],
    ['a score in words', () => withLead({ score: 'five' })],
    ['a score below the scale', () => withLead({ score: 0 })],
    ['a score above the scale', () => withLead({ score: 6 })],
    ['a fit of the person’s own above the scale', () => withLead({ own_fit: 6 })],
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
    [
      'a lead that does not say whether its posting changed since',
      () => withLead({ changed_since_rated: undefined }),
    ],
    ['a lead that does not say whether it has a note', () => withLead({ noted: undefined })],
    ['a lead that does not say whether it has documents', () => withLead({ keeps_documents: undefined })],
    ['a lead that does not say whether it has closed', () => withLead({ closed_at: undefined })],
    ['a day it closed that is not a date', () => withLead({ closed_at: 'lately' })],
    ['a reason to weigh it that is not text', () => withLead({ still_weighing: 1 })],
    ['matches that are not a list', () => withLead({ matches: 'Go' })],
    ['a gap that is not text', () => withLead({ gaps: [7] })],
    ['a pay ask in words', () => withLead({ pay_ask: 'plenty' })],
    ['posted pay that is not a whole number', () => withLead({ posted_pay_low: 1.5 })],
    ['a workplace it does not know', () => withLead({ workplace: 'anywhere' })],
    ['a workplace every object inherits', () => withLead({ workplace: 'toString' })],
  ])('says that the page is too old for %s', async (_case, reply) => {
    stubFetch(async () => reply())

    await expect(read()).resolves.toBe('page-too-old')
  })

  it('gives the rule that text it does not look for breaks', async () => {
    const msg = 'The text to look for cannot contain control characters'
    const detail = [{ type: 'control_character', loc: ['body', 'company'], msg }]
    stubFetch(async () => answerText(422, JSON.stringify({ detail })))

    await expect(read()).resolves.toEqual({ refused: `${msg}.` })
  })

  it('sends what is looked for and where to start in the body, and nothing in the address', async () => {
    const sent: { url: string; body: unknown }[] = []
    stubFetch(async (url, init) => {
      sent.push({ url, body: JSON.parse(String(init?.body)) })
      return answer(200, LEADS)
    })
    const query = { ...EVERY_LEAD, company: 'Ottermere', workplaces: ['remote' as const] }

    await readLeads(signedIn, query, 100, new AbortController().signal)

    expect(sent).toEqual([{ url: '/api/leads/search', body: { ...query, offset: 100 } }])
  })
})
