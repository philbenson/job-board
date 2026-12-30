import type { SavedModelKeyBody } from '../../api/modelKey.ts'
import type { ModelProvider } from '../../api/modelProviders.ts'

// Sentences of the key's panel, but for those it writes where it shows them. Why the
// scoring stopped on a key that still works is said in `ScoringStopped.tsx`, and how to
// get one in `KeySetup.tsx`.

export const READ_FAILED = 'Could not load your model key.'
export const SAVE_FAILED = 'Could not save the key. Try again.'
// The service goes on checking a key after the connection has dropped, for up to 25
// seconds (CHECK_CEILING_SECONDS in the backend's model_key/check.py), and saves one that works.
export const NOT_SAVED_YET =
  'The key is not saved yet, and may still be being checked. Wait half a minute before you try again.'
export const NOTHING_PASTED = 'Paste a key first.'
export const REMOVE_FAILED = 'Could not remove the key. Try again.'
export const SAVE_UNSURE =
  'Could not tell whether the key was saved. Try again: it is safe to save it twice.'
export const REMOVE_UNSURE =
  'Could not tell whether the key was removed. Try again: it is safe to press twice.'

// Said while it was not known how the key stood, so any other key found settles it.
export const UNSURE = [NOT_SAVED_YET, SAVE_UNSURE, REMOVE_UNSURE]

export const LOADING = 'Loading your model key…'
export const REMOVING = 'Removing the key…'
export const REMOVED = 'Key removed'
export const KEY_SAVED = 'Key saved'

const CHECKED_DATE = new Intl.DateTimeFormat('en-US', { dateStyle: 'medium' })

type KeyFailure = NonNullable<SavedModelKeyBody['failure']>

/** Why the service stopped using the saved key, shown until a key is saved again. */
export function stoppedSentence(
  failure: KeyFailure,
  { name, model, not_permitted_advice }: ModelProvider,
): string {
  const cannotUse = `This key can no longer use ${model}, the model this app runs.`
  const sentences: Record<KeyFailure, string> = {
    rejected: `${name} stopped accepting this key. ${UNTIL_A_NEW_ONE}`,
    // With the advice, the same key may be the one to save.
    'not-permitted':
      not_permitted_advice === ''
        ? `${cannotUse} ${UNTIL_A_NEW_ONE}`
        : `${cannotUse} ${not_permitted_advice} Nothing more is asked of a model until you save a key again.`,
    'no-credit':
      'This key’s account has run out of credit. Add credit, then save the key again: nothing more is asked of a model until you do.',
  }
  return sentences[failure]
}

const UNTIL_A_NEW_ONE = 'Nothing more is asked of a model until you save a new one.'

/**
 * What a key is used for and how much, said before one is given. The number
 * bounds what scoring asks for and may be billed, answered or not, but for a request
 * that the service was stopped in the middle of. It promises no amount of money.
 */
export function dailyLimit(ratings: number, { name }: ModelProvider): string {
  return `Scoring rates up to ${ratings} new postings for you in any 24 hours, newest first, and ${name} bills each one to this key, as it does your interview, the questions you ask about your leads, and the briefs and tailored resumes you ask for.`
}

export function savedLine(saved: SavedModelKeyBody, { name }: ModelProvider): string {
  if (!saved.usable) {
    return `Your saved key ending in ${saved.last_four} can no longer be used. Enter it again.`
  }
  if (saved.failure !== null && saved.failed_at !== null) {
    const stopped = CHECKED_DATE.format(new Date(saved.failed_at))
    return `${name} key ending in ${saved.last_four}, stopped working ${stopped}`
  }
  const checked = CHECKED_DATE.format(new Date(saved.checked_at))
  return `${name} key ending in ${saved.last_four}, checked ${checked}`
}
