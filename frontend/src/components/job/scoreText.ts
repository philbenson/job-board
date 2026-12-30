import type { Lead } from '../../api/leads.ts'
import { HIGHEST_FIT, HIGHEST_SCORE } from '../../api/serviceLimits.ts'

export function scoreFacts(score: number, fit: number | null): [string, string | false] {
  return [
    `Score ${score} out of ${HIGHEST_SCORE}`,
    fit !== null && `Fit ${fit} out of ${HIGHEST_FIT}`,
  ]
}

/** What is known of how well a job fits, from the service and from the person alike. */
export function fitFacts(lead: Lead): (string | false)[] {
  return [
    ...(lead.score === null ? [] : scoreFacts(lead.score, lead.fit)),
    lead.own_fit !== null && `Your fit ${lead.own_fit} out of ${HIGHEST_SCORE}`,
  ]
}
