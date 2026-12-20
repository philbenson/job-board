import type { AddRefusedBody, Link, LinksBody } from '../api/links.ts'

/** A link no reading of its board has reached yet, with any field replaced. */
export function linkWith(fields: Partial<Link> = {}): Link {
  return {
    id: 7,
    source: 'greenhouse',
    board: 'ottermere',
    external_id: '1001',
    pasted_at: '2026-11-07T12:00:00Z',
    state: 'waiting',
    posting: null,
    ...fields,
  }
}

/** A link whose board lists the job, with any field of the posting replaced. */
export function openLink(posting: Partial<NonNullable<Link['posting']>> = {}): Link {
  return linkWith({
    state: 'open',
    posting: {
      title: 'Harbour Engineer',
      company: 'Ottermere Example',
      location: 'Remote',
      url: 'https://jobs.example.com/1001',
      scoring: 'not_yet',
      score: null,
      reason: null,
      fit: null,
      marked: null,
      ...posting,
    },
  })
}

/** A reply the contract allows, typed so it changes when the backend's does. */
export function linksAnswer(
  status: number,
  body: LinksBody | Link | AddRefusedBody | { detail: string },
): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    }),
  )
}
