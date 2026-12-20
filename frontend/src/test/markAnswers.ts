import type { Lead } from '../api/leads.ts'
import type { Mark, MarkRefusedBody, MarksBody } from '../api/marks.ts'

/** A lead with every detail a rating can have, with any field replaced. */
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

/** A lead marked as applied for, with any field of the mark replaced. */
export function markWith(fields: Partial<Mark> = {}): Mark {
  const lead = fields.lead ?? leadWith({ posting_id: fields.posting_id ?? 7 })
  return {
    posting_id: lead.posting_id,
    kind: 'applied',
    reason: null,
    marked_at: '2026-11-07T12:00:00Z',
    listed: true,
    ...fields,
    lead,
  }
}

/** A reply the contract allows, typed so it changes when the backend's does. */
export function marksAnswer(
  status: number,
  body: MarksBody | Mark | MarkRefusedBody | { detail: string },
): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    }),
  )
}

/** The answer to a mark taken back. */
export function undoneAnswer(): Promise<Response> {
  return Promise.resolve(new Response(null, { status: 204 }))
}
