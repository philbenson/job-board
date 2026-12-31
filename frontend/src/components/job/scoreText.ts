import type { Lead } from '../../api/leads.ts'
import { HIGHEST_FIT, HIGHEST_SCORE } from '../../api/serviceLimits.ts'

export function scoreFacts(score: number, fit: number | null): [string, string | false] {
  return [
    `Score ${score} out of ${HIGHEST_SCORE}`,
    fit !== null && `Fit ${fit} out of ${HIGHEST_FIT}`,
  ]
}

export function ownFitFact(ownFit: number | null): string | false {
  return ownFit !== null && `Your fit ${ownFit} out of ${HIGHEST_SCORE}`
}

/** What is known of how well a job fits, from the service and from the person alike. */
export function fitFacts(lead: Lead): (string | false)[] {
  return [
    ...(lead.score === null ? [] : scoreFacts(lead.score, lead.fit)),
    ownFitFact(lead.own_fit),
  ]
}
