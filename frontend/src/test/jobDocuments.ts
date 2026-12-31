import type { DocumentToWrite, JobDocument } from '../api/jobDocuments.ts'

/** What is sent for the document of `documentWith`. */
export const LETTER: DocumentToWrite = {
  kind: 'cover-letter',
  title: 'Letter to the harbour crew',
  about: null,
  written_on: null,
  text: 'Dear crew,\n\nI keep piers standing.',
}

/** A document beside a job, of which nothing more is known than its kind and its title. */
export function documentWith(fields: Partial<JobDocument> = {}): JobDocument {
  return {
    id: 3,
    ...LETTER,
    ...fields,
  }
}
