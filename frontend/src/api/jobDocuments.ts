import { type Check, fieldsOf, isDay, isText, orNull, passes } from './checks.ts'
import { isNoSuchLead, NO_LONGER_A_LEAD } from './leadRefused.ts'
import { type RefusedFields, refusedFields } from './refusals.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
import type { paths } from './schema.ts'
import { isNumber, listOf } from './writings.ts'

type DocumentsRoute = paths['/leads/{posting_id}/documents']['get']
type DocumentRoute = paths['/leads/{posting_id}/documents/{document_id}']

/** A document that the person brought and keeps beside a job, as text. */
export type JobDocument =
  DocumentsRoute['responses'][200]['content']['application/json'][number]

/** All that a document says, which an add and a change both send. */
export type DocumentToWrite = DocumentRoute['put']['requestBody']['content']['application/json']

type NoSuchDocumentBody =
  DocumentRoute['delete']['responses'][404]['content']['application/json']

const NO_SUCH_DOCUMENT: NoSuchDocumentBody['detail'] = 'no such document'

/** Said of one that was removed in another tab, or on another device, while it was changed. */
export const DOCUMENT_GONE: Refused = {
  refused:
    'Nothing was saved: this document is not there any more. To keep what you typed, copy it and add a document with it.',
}

/**
 * The longest wait for the documents of a job, or to send the text of one. They all come in
 * one answer, which can be more than a megabyte, where most answers are of a few lines.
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

/** Two of these keep two documents, whatever they say: `addOnce` in `job/` sees to that. */
export function addJobDocument(
  getToken: GetToken,
  postingId: number,
  document: DocumentToWrite,
  signal: AbortSignal,
): Promise<Outcome<{ document: JobDocument } | RefusedFields>> {
  return request<{ document: JobDocument } | RefusedFields>({
    getToken,
    path: `/leads/${postingId}/documents`,
    method: 'POST',
    json: document,
    signal,
    limitMs: DOCUMENTS_LIMIT_MS,
    read: (status, body) => {
      if (isNoSuchLead(status, body)) {
        return { refused: NO_LONGER_A_LEAD }
      }
      return status === 201 ? documentIn(body) : refusedFields(status, body)
    },
  })
}

/** Puts `document` in the place of all that the one there says. */
export function replaceJobDocument(
  getToken: GetToken,
  postingId: number,
  id: number,
  document: DocumentToWrite,
  signal: AbortSignal,
): Promise<Outcome<{ document: JobDocument } | RefusedFields>> {
  return request<{ document: JobDocument } | RefusedFields>({
    getToken,
    path: `/leads/${postingId}/documents/${id}`,
    method: 'PUT',
    json: document,
    signal,
    limitMs: DOCUMENTS_LIMIT_MS,
    read: (status, body) => {
      if (isNoSuchDocument(status, body)) {
        return DOCUMENT_GONE
      }
      return status === 200 ? documentIn(body) : refusedFields(status, body)
    },
  })
}

/** "removed" also when it had already gone. */
export function removeJobDocument(
  getToken: GetToken,
  postingId: number,
  id: number,
  signal: AbortSignal,
): Promise<Outcome<'removed'>> {
  return request<'removed'>({
    getToken,
    path: `/leads/${postingId}/documents/${id}`,
    method: 'DELETE',
    signal,
    read: (status, body) => (status === 204 || isNoSuchDocument(status, body) ? 'removed' : null),
  })
}

function documentIn(body: unknown): { document: JobDocument } | null {
  return passes(body, DOCUMENT_FIELDS) ? { document: body as JobDocument } : null
}

function isNoSuchDocument(status: number, body: unknown): boolean {
  return status === 404 && fieldsOf<NoSuchDocumentBody>(body)?.detail === NO_SUCH_DOCUMENT
}
