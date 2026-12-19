// The tops of the backend's scales, said with every score and fit.
const HIGHEST_SCORE = 5
const HIGHEST_FIT = 100

/** A rating's score and its fit, as facts for a line; the fit is false when the rating has none. */
export function scoreFacts(score: number, fit: number | null): [string, string | false] {
  return [
    `Score ${score} out of ${HIGHEST_SCORE}`,
    fit !== null && `Fit ${fit} out of ${HIGHEST_FIT}`,
  ]
}
