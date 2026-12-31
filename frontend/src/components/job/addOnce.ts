import {
  addJobDocument,
  type DocumentToWrite,
  type JobDocument,
  readJobDocuments,
  replaceJobDocument,
} from '../../api/jobDocuments.ts'
import type { RefusedFields } from '../../api/refusals.ts'
import { failed, type GetToken, type Outcome } from '../../api/request.ts'
import { isWhatWasSent } from './documentFields.ts'

/** What one form has sent of a new document with no answer, and which ones there were before. */
export type NewDocument = { before: readonly number[]; unanswered: DocumentToWrite[] }

/**
 * Adds a document, once however often it is saved. The service would keep two of the same
 * words, so one that was sent with no answer is looked for: at once, and again before
 * anything else is sent. It is the one that was not there before and says what was sent. Words
 * typed since then take its place.
 *
 * Resolves to "unknown" while it is not found or cannot be looked for. A request that the
 * service takes in after such a look, and before the next save, is what this cannot tell.
 */
export async function addOnce(
  getToken: GetToken,
  postingId: number,
  document: DocumentToWrite,
  { before, unanswered }: NewDocument,
  signal: AbortSignal,
): Promise<Outcome<{ document: JobDocument } | RefusedFields>> {
  const lookForIt = async () => {
    const now = await readJobDocuments(getToken, postingId, signal)
    if (now === 'aborted' || failed(now)) {
      return now === 'not-sent' ? 'unknown' : now
    }
    const found = now.kept.find(
      (one) =>
        !before.includes(one.id) && unanswered.some((sent) => isWhatWasSent(one, sent)),
    )
    return { found }
  }

  if (unanswered.length > 0) {
    const looked = await lookForIt()
    if (typeof looked === 'string') {
      return looked
    }
    if (looked.found !== undefined) {
      if (isWhatWasSent(looked.found, document)) {
        return { document: looked.found }
      }
      unanswered.push(document)
      return replaceJobDocument(getToken, postingId, looked.found.id, document, signal)
    }
  }
  const came = await addJobDocument(getToken, postingId, document, signal)
  if (came !== 'unknown') {
    return came
  }
  unanswered.push(document)
  const looked = await lookForIt()
  if (typeof looked === 'string') {
    return looked
  }
  return looked.found === undefined ? 'unknown' : { document: looked.found }
}
