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
 * anything else is sent. It is the one that was not there before and says what was sent.
 *
 * Words typed since may have been sent with no answer too, and either may arrive late. So the
 * look after a send takes only what was just sent for it. The look before one takes what is
 * about to be sent first, and otherwise an earlier one, whose place those words then take.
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
  const look = async () => {
    const now = await readJobDocuments(getToken, postingId, signal)
    if (now === 'aborted' || failed(now)) {
      return now
    }
    const arrived = now.kept.filter((one) => !before.includes(one.id))
    return {
      asked: arrived.find((one) => isWhatWasSent(one, document)),
      earlier: arrived.find((one) => unanswered.some((sent) => isWhatWasSent(one, sent))),
    }
  }

  if (unanswered.length > 0) {
    const found = await look()
    if (typeof found === 'string') {
      return found === 'not-sent' ? 'unknown' : found
    }
    if (found.asked !== undefined) {
      return { document: found.asked }
    }
    if (found.earlier !== undefined) {
      unanswered.push(document)
      return replaceJobDocument(getToken, postingId, found.earlier.id, document, signal)
    }
  }
  const came = await addJobDocument(getToken, postingId, document, signal)
  if (came !== 'unknown') {
    return came
  }
  unanswered.push(document)
  const found = await look()
  if (found === 'aborted') {
    return found
  }
  // Why a look failed tells nothing of whether the document was added.
  return typeof found === 'string' || found.asked === undefined
    ? 'unknown'
    : { document: found.asked }
}
