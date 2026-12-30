import { HIGHEST_FIT, HIGHEST_SCORE } from '../../api/serviceLimits.ts'

export function scoreFacts(score: number, fit: number | null): [string, string | false] {
  return [
    `Score ${score} out of ${HIGHEST_SCORE}`,
    fit !== null && `Fit ${fit} out of ${HIGHEST_FIT}`,
  ]
}
