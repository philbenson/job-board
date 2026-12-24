import type { FailureCode } from '../api/interview.ts'

/**
 * What the alert line says when the interviewer's last turn failed, or the last
 * question about the leads, by the code the backend gives: so none names the
 * interviewer. Keyed by the generated union, so a code the backend adds fails
 * the type check until it has its sentence. The interview offers Try again for
 * each: where the key is the problem, the retry's own refusal says so.
 */
export const FAILURE_SENTENCES: Record<FailureCode, string> = {
  'timed-out': 'Anthropic took too long to answer.',
  'connection-error': 'Could not reach Anthropic.',
  rejected: 'Anthropic did not accept your key. Save a working key above.',
  // The page does not hold the model's name; a key refused as it is saved is
  // told it by the service.
  'not-permitted':
    'Your key is not allowed to use this model. Save another key above, or save this one again to see which model it needs.',
  'model-not-found': 'Anthropic no longer offers the model this needs.',
  'country-refused':
    "The model's provider does not serve the country this service asks from. Your key is not the cause.",
  'billing-or-country':
    "The model's provider refused the request. Either the project your key belongs to has no billing set up, or the provider does not serve the country this service asks from.",
  'no-credit':
    'Your Anthropic account is out of credit, or has reached a spending limit: one you set, or the monthly one of its usage tier. See How to get a key, above.',
  'rate-limited': 'Anthropic is limiting requests on your key. Wait a minute.',
  'server-error': 'Anthropic had a problem on its side.',
  refused: 'Anthropic refused the request.',
  'cut-off': 'The reply ran past its length limit.',
  'empty-reply': 'Anthropic sent an empty reply.',
  declined: 'The model declined to reply.',
  'not-sealed-here': 'Your key was saved under another setup of this service. Save it again above.',
  unopenable: 'Your saved key could not be opened. Save it again above.',
  'key-gone':
    'The key this ran on was removed, replaced or refused while it ran, so it stopped. Nothing more was spent on that key.',
  interrupted: 'The service restarted before the reply came.',
  unexpected: "Something went wrong on the service's side.",
}
