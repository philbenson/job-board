import { type Check, isDay, isText, orNull, passes } from './checks.ts'
import { isNoSuchLead } from './leadRefused.ts'
import { type GetToken, type Outcome, request } from './request.ts'
import type { paths } from './schema.ts'
import { isNumber, listOf } from './writings.ts'

type DocumentsRoute = paths['/leads/{posting_id}/documents']['get']

/** A document that the person brought and keeps beside a job, as text. */
export type JobDocument =
  DocumentsRoute['responses'][200]['content']['application/json'][number]

/**
 * The longest wait for the documents of a job. They all come in one answer, which can be
 * more than a megabyte, where most answers are of a few lines.
 */
const DOCUMENTS_LIMIT_MS = 15_000

export const DOCUMENT_KIND_NAMES: Record<JobDocument['kind'], string> = {
  resume: 'Resume',
  'cover-letter': 'Cover letter',
  'interview-guide': 'Interview guide',
  notes: 'Notes',
  briefing: 'Briefing',
}

const DOCUMENT_FIELDS: Record<keyof JobDocument, Check> = {
  id: isNumber,
  kind: (value) => isText(value) && Object.hasOwn(DOCUMENT_KIND_NAMES, value as string),
  title: isText,
  about: orNull(isText),
  written_on: orNull(isDay),
  text: isText,
}

const isListOfDocuments = listOf((value) => passes(value, DOCUMENT_FIELDS))

/**
 * In the order that the service gives them. A job that is no longer theirs has none, since
 * one with a document stays theirs.
 */
export function readJobDocuments(
  getToken: GetToken,
  postingId: number,
  signal: AbortSignal,
): Promise<Outcome<{ kept: JobDocument[] }>> {
  return request<{ kept: JobDocument[] }>({
    getToken,
    path: `/leads/${postingId}/documents`,
    signal,
    limitMs: DOCUMENTS_LIMIT_MS,
    read: (status, body) => {
      if (isNoSuchLead(status, body)) {
        return { kept: [] }
      }
      return status === 200 && isListOfDocuments(body) ? { kept: body as JobDocument[] } : null
    },
  })
}
