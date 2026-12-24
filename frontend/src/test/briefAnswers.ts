import { vi } from 'vitest'
import type { BriefOfJob, WrittenBrief } from '../api/briefs.ts'

/** No brief about the job yet, with any field replaced. One it is given is the last asked for. */
export function briefOfJobWith(fields: Partial<BriefOfJob> = {}): BriefOfJob {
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

/** The answer to a brief thrown away. */
export const thrownAway = (): Promise<Response> =>
  Promise.resolve(new Response(null, { status: 204 }))

type Reply = () => Promise<Response>

/** A request that never answers. */
export const never: Reply = () => new Promise<Response>(() => {})

const BRIEF_ROUTE = /^\/api\/leads\/\d+\/brief(\?brief=\d+)?$/

/**
 * Stands in for the three routes of a brief, whichever job it is of. Each
 * request to one takes its next reply, the last of them again once there is no
 * other, and a route with none never answers. Any other request goes to
 * `others`, or fails.
 */
export function stubBriefService({
  read = [],
  write = [],
  remove = [],
  others = (url) => Promise.reject(new TypeError(`unexpected request to ${url}`)),
}: {
  read?: Reply[]
  write?: Reply[]
  remove?: Reply[]
  others?: (url: string, init?: RequestInit) => Promise<Response>
}) {
  const replies: Record<string, Reply[]> = {
    GET: [...read],
    POST: [...write],
    DELETE: [...remove],
  }
  const asked: string[] = []
  const tokens = new Set<string | null>()
  vi.stubGlobal('fetch', (url: string, init?: RequestInit) => {
    if (!BRIEF_ROUTE.test(url)) {
      return others(url, init)
    }
    const method = init?.method ?? 'GET'
    asked.push(`${method} ${url.replace('/api/leads/', '')}`)
    tokens.add(new Headers(init?.headers).get('Authorization'))
    const left = replies[method] ?? []
    return ((left.length > 1 ? left.shift() : left[0]) ?? never)()
  })
  return {
    /** The requests about briefs so far, as "GET 7/brief". */
    asked,
    tokens,
  }
}
