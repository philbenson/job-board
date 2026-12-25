import type { FailureCode } from '../api/interview.ts'
import type { ModelProvider } from '../api/modelProviders.ts'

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
 * `saved` is that provider, or null where none is known, and adds only advice
 * that says itself whose keys it is for.
 */
export function failureSentence(code: FailureCode, saved: ModelProvider | null): string {
  const googles = saved?.code === 'google' ? GOOGLES_ADVICE[code] : undefined
  return SENTENCES[code] + (googles === undefined ? '' : ` ${googles}`)
}

const GOOGLES_ADVICE: Partial<Record<FailureCode, string>> = {
  // Google's limits are lowest for a project with no billing
  // (https://aistudio.google.com/docs/rate-limits, read on 2026-12-25), so one may be
  // refused as if it asked too often.
  'rate-limited':
    'If that was a Google key and it goes on, check that its project has billing set up: Google may refuse one that has none in the same way.',
  // Google refuses a key whose project owes it money in the same way: see
  // _KEY_OR_UNPAID in backend/src/job_board/providers/google.py.
  'not-permitted':
    'If that was a Google key, look at Google’s Billing page before you save another. If it shows a problem, such as an unpaid balance, put it right there and save the same key again: a new key of that project would be refused too.',
}

const SENTENCES: Record<FailureCode, string> = {
  'timed-out': 'The model’s provider took too long to answer.',
  'connection-error': 'Could not reach the model’s provider.',
  rejected:
    'The model’s provider did not accept the key this ran on. If it is still your key, save a working one above.',
  // The page does not hold the model's name; a key refused as it is saved is
  // told it by the service.
  'not-permitted':
    'The key this ran on is not allowed to use the model this needs. If it is still your key, save another above, or save it again to see which model that is.',
  'model-not-found': 'The model’s provider no longer offers the model this needs.',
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
  'cut-off': 'The reply ran past its length limit.',
  'empty-reply': 'The model’s provider sent an empty reply.',
  declined: 'The model declined to reply.',
  'not-sealed-here': 'Your key was saved under another setup of this service. Save it again above.',
  unopenable: 'Your saved key could not be opened. Save it again above.',
  'key-gone':
    'The key this ran on was removed, replaced or refused while it ran, so it stopped. Nothing more was spent on that key.',
  interrupted: 'The service restarted before the reply came.',
  unexpected: 'Something went wrong on the service’s side.',
}
