import type { BriefOfJob, WrittenBrief } from '../api/briefs.ts'
import type { Reply } from './requests.ts'
import { type Others, type Stands, stubWritingRoutes } from './writingService.ts'

export { thrownAway } from './writingService.ts'

/** No brief about the job yet, with any field replaced. One it is given is the last asked for. */
export function briefOfJobWith(fields: Stands<BriefOfJob> = {}): BriefOfJob {
  return {
    brief: null,
    running: false,
    last_asked: fields.brief?.id ?? null,
    failure: null,
    left: 10,
    a_day: 10,
    next_at: null,
    ...fields,
  }
}

/** A brief with one line of each kind, with any field replaced. */
export function writtenBriefWith(fields: Partial<WrittenBrief> = {}): WrittenBrief {
  return {
    id: 12,
    job: ['You would keep the harbour cranes running.'],
    fits: [
      {
        asked: 'Go in production',
        have: 'You ran services in Go for eight years.',
        words: 'Eight years of Go',
        found_in: 'resume',
      },
    ],
    gaps: [{ asked: 'Kubernetes', say: 'You have not run it, and would learn it here.' }],
    questions: ['How many people share the night watch?'],
    not_said: ['What it pays.'],
    dropped: 0,
    posting_read_at: '2026-12-24T15:00:00.123456Z',
    changed: false,
    ...fields,
  }
}

export function briefAnswer(
  status: number,
  body: BriefOfJob | { detail: string },
): Promise<Response> {
  return Promise.resolve(Response.json(body, { status }))
}

const BRIEF_ROUTE = /^\/api\/leads\/\d+\/brief(\?brief=\d+)?$/

/** Stands in for the three routes of a brief, as stubWritingRoutes says. */
export function stubBriefService({
  read = [],
  write = [],
  remove = [],
  others,
}: {
  read?: Reply[]
  write?: Reply[]
  remove?: Reply[]
  others?: Others
}) {
  return stubWritingRoutes(BRIEF_ROUTE, { GET: read, POST: write, DELETE: remove }, others)
}
