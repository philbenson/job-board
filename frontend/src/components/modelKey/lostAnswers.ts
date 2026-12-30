import { readModelKey, type SavedModelKeyBody } from '../../api/modelKey.ts'
import { failed, type GetToken, type Refused, whyNot } from '../../api/request.ts'
import { NOT_SAVED_YET, REMOVE_FAILED, REMOVE_UNSURE, SAVE_UNSURE } from './modelKeyWords.ts'

/** What a save that had no answer came to, by the key there is now. */
export async function savedAfterAll(
  getToken: GetToken,
  signal: AbortSignal,
  isIt: (now: SavedModelKeyBody) => boolean,
): Promise<{ saved: SavedModelKeyBody } | Refused | 'aborted'> {
  const now = await readModelKey(getToken, signal)
  if (now === 'aborted') {
    return now
  }
  if (failed(now)) {
    return { refused: whyNot(now, SAVE_UNSURE) }
  }
  return now !== 'none' && isIt(now.saved) ? now : { refused: NOT_SAVED_YET }
}

/** What a removal that had no answer came to. */
export async function removedAfterAll(
  getToken: GetToken,
  signal: AbortSignal,
): Promise<'removed' | Refused | 'aborted'> {
  const now = await readModelKey(getToken, signal)
  if (now === 'aborted') {
    return now
  }
  if (failed(now)) {
    return { refused: whyNot(now, REMOVE_UNSURE) }
  }
  return now === 'none' ? 'removed' : { refused: REMOVE_FAILED }
}
