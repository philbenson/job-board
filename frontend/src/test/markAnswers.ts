import type { Update } from '../api/applicationUpdates.ts'
import type { Lead } from '../api/leads.ts'
import type { Mark, MarkKind, MarkRefusedBody, MarksBody, UndoRefusedBody } from '../api/marks.ts'
import type { Standing } from '../api/standing.ts'

/** What the backend says of each, NEWER_MARK in its marks/routes.py. */
export const NEWER: Record<MarkKind, string> = {
  applied:
    'This job has a newer mark than the one shown: you applied to it. Nothing was undone.',
  passed:
    'This job has a newer mark than the one shown: you passed on it. Nothing was undone.',
}

/**
 * The backend's MAX_UPDATES, in its marks/updates.py, and what it says past that,
 * TOO_MANY in its marks/update_routes.py.
 */
export const MAX_UPDATES = 50
export const TOO_MANY = `This application has ${MAX_UPDATES} updates, the most it can hold. Remove one to add another.`

/** A lead with every detail a rating can have. */
export function leadWith(fields: Partial<Lead> = {}): Lead {
  return {
    posting_id: 7,
    title: 'Harbour Engineer',
    company: 'Ottermere Example',
    location: 'Remote',
    url: `https://boards.example.com/jobs/${fields.posting_id ?? 7}`,
    source: 'greenhouse',
    published_at: '2026-09-01T12:00:00Z',
    score: 4,
    reason: 'A close match.',
    scored_at: '2026-09-02T12:00:00Z',
    own_fit: null,
    fit: 81,
    matches: ['Eight years of Go'],
    gaps: ['No Kubernetes'],
    pay_ask: 210_000,
    posted_pay_low: 180_000,
    posted_pay_high: 220_000,
    workplace: 'remote',
    rank: 74,
    ...fields,
  }
}

/** What a lead has none of when its job has no rating. */
export const NO_RATING = {
  score: null,
  reason: null,
  scored_at: null,
  fit: null,
  matches: null,
  gaps: null,
  pay_ask: null,
  posted_pay_low: null,
  posted_pay_high: null,
} satisfies Partial<Lead>

export function markWith(fields: Partial<Mark> = {}): Mark {
  const lead = fields.lead ?? leadWith({ posting_id: fields.posting_id ?? 7 })
  return {
    posting_id: lead.posting_id,
    kind: 'applied',
    reason: null,
    marked_at: '2026-11-07T12:00:00Z',
    happened_on: null,
    still_open: true,
    has_brief: false,
    has_resume: false,
    own_fit: null,
    still_weighing: null,
    noted: false,
    keeps_documents: false,
    updates: [],
    ...fields,
    lead,
  }
}

export function updateWith(fields: Partial<Update> = {}): Update {
  return {
    id: 3,
    happened_on: '2026-12-18',
    stage: 'interview',
    note: null,
    written_at: '2026-12-18T15:00:00.123456Z',
    ...fields,
  }
}

/**
 * The type of `body`, here and in the answers of the other files, names what the
 * contract allows, so a test fails to compile once the backend's bodies change. Widen
 * none to let a wrong one through.
 */
export function marksAnswer(
  status: number,
  body: MarksBody | Mark | Update | MarkRefusedBody | UndoRefusedBody | { detail: string },
): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    }),
  )
}

/** How a lead stands now: not marked and not starred, unless a field says so. */
export function standingAnswer(fields: Partial<Standing> = {}): Promise<Response> {
  const standing: Standing = { mark: null, starred: false, ...fields }
  return Promise.resolve(Response.json(standing))
}

/** The answer to an undo that would lose more updates than it was told of. */
export function undoRefused(updates: number): Promise<Response> {
  return marksAnswer(409, { detail: `This application has ${updates} updates.`, updates })
}

/** The answer to an undo of a mark that another has replaced since. */
export function newerMark(marked: MarkKind): Promise<Response> {
  return marksAnswer(409, { detail: NEWER[marked], marked })
}

export function undoneAnswer(): Promise<Response> {
  return Promise.resolve(new Response(null, { status: 204 }))
}
