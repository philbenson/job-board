import type { ListedOwnJob, NamedOwnJob, OwnJobAsSaid, OwnJobsBody } from '../api/ownJobs.ts'

/** An answer of the routes of a person's own jobs, held to the bodies that they give. */
export function ownJobsAnswer(
  status: number,
  body: OwnJobsBody | OwnJobAsSaid | NamedOwnJob,
): Promise<Response> {
  return Promise.resolve(new Response(JSON.stringify(body), { status }))
}

/** An open job that the person added, with a text, that no rating has reached yet. */
export function ownJobWith(fields: Partial<ListedOwnJob> = {}): ListedOwnJob {
  return {
    posting_id: 41,
    title: 'Dock builder',
    company: 'Ottermere Example',
    location: 'Leeds',
    url: 'https://jobs.example.com/41',
    found_at: '2026-12-18T12:00:00Z',
    closed_at: null,
    scoring: 'not_yet',
    score: null,
    fit: null,
    marked: null,
    on_a_board: false,
    ...fields,
  }
}

/** The same job as it is read to be corrected, with every field filled. */
export function ownJobAsSaid(fields: Partial<OwnJobAsSaid> = {}): OwnJobAsSaid {
  return {
    posting_id: 41,
    title: 'Dock builder',
    company: 'Ottermere Example',
    location: 'Leeds',
    workplace: 'hybrid',
    url: 'https://jobs.example.com/41',
    description: 'Build the dock.\n\nBring your own hammer.',
    pay_summary: '£50,000 a year',
    found_at: '2026-12-18T12:00:00Z',
    published_at: '2026-12-11T12:00:00Z',
    closed_at: null,
    rated: false,
    ...fields,
  }
}
