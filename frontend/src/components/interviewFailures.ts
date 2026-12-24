import type { FailureCode } from '../api/interview.ts'
import type { ModelProvider } from '../api/modelProviders.ts'
import { providerWords } from './providerWords.ts'

/**
 * What the alert line says when the interviewer's last turn failed, or the last
 * question about the leads or a brief about one, by the code the backend gives:
 * so none names the interviewer. `provider` is the saved key's, or null where none is known.
 * Keyed by the generated union, so a code the backend adds fails the type check
 * until it has its sentence. The interview offers Try again for each: where the
 * key is the problem, the retry's own refusal says so.
 */
export function failureSentence(code: FailureCode, provider: ModelProvider | null): string {
  return sentences(provider)[code]
}

function sentences(provider: ModelProvider | null): Record<FailureCode, string> {
  const { inside, first } = providerWords(provider)
  // Google refuses a project with no billing as it does one asking too often.
  const limited =
    provider?.code === 'google'
      ? ' If it goes on, check that the project your key belongs to has billing set up: Google may refuse one that has none in the same way.'
      : ''
  return {
    'timed-out': `${first} took too long to answer.`,
    'connection-error': `Could not reach ${inside}.`,
    rejected: `${first} did not accept your key. Save a working key above.`,
    // The page does not hold the model's name; a key refused as it is saved is
    // told it by the service.
    'not-permitted':
      'Your key is not allowed to use this model. Save another key above, or save this one again to see which model it needs.',
    'model-not-found': `${first} no longer offers the model this needs.`,
    'country-refused': `${first} does not serve the country this service asks from. Your key is not the cause.`,
    'billing-or-country': `${first} refused the request. Either the project your key belongs to has no billing set up, or ${inside} does not serve the country this service asks from.`,
    'no-credit': `Your account with ${inside} is out of credit, or has reached a spending limit: one you set, or the monthly one of its usage tier. See How to get a key, above.`,
    'rate-limited': `${first} is limiting requests on your key. Wait a minute.${limited}`,
    'server-error': `${first} had a problem on its side.`,
    refused: `${first} refused the request.`,
    'cut-off': 'The reply ran past its length limit.',
    'empty-reply': `${first} sent an empty reply.`,
    declined: 'The model declined to reply.',
    'not-sealed-here': 'Your key was saved under another setup of this service. Save it again above.',
    unopenable: 'Your saved key could not be opened. Save it again above.',
    'key-gone':
      'The key this ran on was removed, replaced or refused while it ran, so it stopped. Nothing more was spent on that key.',
    interrupted: 'The service restarted before the reply came.',
    unexpected: "Something went wrong on the service's side.",
  }
}
