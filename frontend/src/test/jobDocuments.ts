import type { JobDocument } from '../api/jobDocuments.ts'

/** A document beside a job, of which nothing more is known than its kind and its title. */
export function documentWith(fields: Partial<JobDocument> = {}): JobDocument {
  return {
    id: 3,
    kind: 'cover-letter',
    title: 'Letter to the harbour crew',
    about: null,
    written_on: null,
    text: 'Dear crew,\n\nI keep piers standing.',
    ...fields,
  }
}
