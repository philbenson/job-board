import { type Outcome, whyNot } from '../../api/request.ts'

/** What to say when neither a save's answer nor a read tells whether it was made. */
export const SAVE_UNSURE =
  'Could not tell whether that was saved. Your changes are still here: save them again.'

/** A save that had no answer and is not known to have been made, with what to say of it. */
export type Lost = { lost: string }

/**
 * What a save that had no answer came to, by `reading` what is stored now: that
 * read, when `isSent` says it holds what was sent. When `isOld` says nothing has
 * changed, the save was not made, and `notSaved` says so. Anything else may be
 * the save as the backend keeps it, or somebody else's after it.
 */
export async function lookedUp<Read extends object>(
  reading: Promise<Outcome<Read>>,
  isSent: (now: Read) => boolean,
  isOld: (now: Read) => boolean,
  notSaved: string,
): Promise<Read | Lost | 'aborted'> {
  const now = await reading
  if (typeof now === 'string') {
    return now === 'aborted' ? now : { lost: whyNot(now, SAVE_UNSURE) }
  }
  if (isSent(now)) {
    return now
  }
  return { lost: isOld(now) ? notSaved : SAVE_UNSURE }
}

/** Whether a save's outcome is one that `lookedUp` could not find made. */
export function isLost(outcome: unknown): outcome is Lost {
  return typeof outcome === 'object' && outcome !== null && 'lost' in outcome
}
