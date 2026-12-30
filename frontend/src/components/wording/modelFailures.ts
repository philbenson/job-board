import type { FailureCode } from '../../api/interview.ts'
import type { ModelProvider } from '../../api/modelProviders.ts'

/**
 * What the alert line says when the interviewer's last turn failed, or the last
 * question about the leads, brief or tailored resume, by the code the backend
 * gives: so none names the interviewer. Keyed by the generated union, so a code
 * the backend adds fails the type check until it has its sentence. The interview
 * offers Try again for each: where the key is the problem, the retry's own
 * refusal says so.
 *
 * None names the provider that failed either. The backend keeps the code alone,
 * and the key may have been replaced by another provider's since, so that naming
 * the saved key's provider would lay the failure on one that was never asked.
 * `saved` is that provider, or null where none is known. What is said for one
 * provider alone comes after an "if" that names a key of that provider's.
 */
export function failureSentence(code: FailureCode, saved: ModelProvider | null): string {
  if (code === 'rate-limited' && saved?.code === 'google') {
    return `${SENTENCES[code]} ${GOOGLES_LIMITS}`
  }
  if (code === 'not-permitted' && saved !== null) {
    return `${NOT_PERMITTED} If you have saved another key since, just try again. If this ran on the ${saved.name} key saved above, the model it may not use is ${saved.model}. ${saved.not_permitted_advice || 'Save another key above.'}`
  }
  return SENTENCES[code]
}

// Google's limits are lowest for a project with no billing
// (https://aistudio.google.com/docs/rate-limits, read on 2026-12-25), so one may be
// refused as if it asked too often.
const GOOGLES_LIMITS =
  'If that was a Google key and it goes on, check that its project has billing set up: Google may refuse one that has none in the same way.'

const NOT_PERMITTED = 'The key this ran on is not allowed to use the model this needs.'

const SENTENCES: Record<FailureCode, string> = {
  'timed-out': 'The model’s provider took too long to answer.',
  'connection-error': 'Could not reach the model’s provider.',
  rejected:
    'The model’s provider did not accept the key this ran on. If it is still your key, save a working one above.',
  'not-permitted': `${NOT_PERMITTED} If it is still your key, save another above.`,
  'model-not-found':
    'The model’s provider did not find the model this needs. Either the key this ran on may not use it, or it is no longer offered. If a second key fails in the same way, it is the service that must change: tell whoever runs it.',
  'country-refused':
    'The model’s provider does not serve the country this service asks from. Your key is not the cause.',
  'billing-or-country':
    'The model’s provider refused the request. Either the project of the key this ran on has no billing set up, or the provider does not serve the country this service asks from.',
  'no-credit':
    'The account of the key this ran on is out of credit, or has reached a spending limit: one you set, or the monthly one of its usage tier. See How to get a key, above.',
  'rate-limited':
    'The model’s provider is limiting requests on the key this ran on. Wait a minute.',
  'server-error': 'The model’s provider had a problem on its side.',
  refused: 'The model’s provider refused the request.',
  'cut-off': 'The reply came unfinished.',
  // Said too of a whole reply in which nothing could be read or kept, which the person paid for.
  'empty-reply': 'The model’s reply held nothing that could be used.',
  declined: 'The model declined to reply.',
  'not-sealed-here': 'Your key was saved under another setup of this service. Save it again above.',
  unopenable: 'Your saved key could not be opened. Save it again above.',
  'key-gone':
    'The key this ran on was removed, replaced or refused while it ran, so it stopped. Nothing more was spent on that key.',
  // The reply may have come all the same, and the run stopped before it could say so.
  interrupted: 'The service stopped before this was finished.',
  unexpected: 'Something went wrong on the service’s side.',
}
