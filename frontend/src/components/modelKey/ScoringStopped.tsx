import type { SavedModelKeyBody } from '../../api/modelKey.ts'
import type { ModelProvider } from '../../api/modelProviders.ts'
import { OutsideLink } from '../controls/OutsideLink.tsx'
import { timeText } from '../wording/timeText.ts'

/**
 * Why scoring last stopped on a key that still works, and what its owner can do
 * about it. Scoring runs with nobody at the page, so this is where they learn of
 * it. Nothing is said of a key that has failed or cannot be opened, for which the
 * panel says something else to do. The steps to a key are pointed to only while
 * those on the page are its company's, as `withItsSteps` says.
 */
export function ScoringStopped({
  saved,
  owner,
  withItsSteps,
}: {
  saved: SavedModelKeyBody
  owner: ModelProvider
  withItsSteps: boolean
}) {
  const { scoring_stopped: stop, scoring_stopped_at: at, provider, failure, usable } = saved
  if (stop === null || at === null || failure !== null || !usable) {
    return null
  }
  const when = `Scoring last stopped on ${timeText(new Date(at))}:`
  switch (stop) {
    case 'spend-limit':
      return (
        <p>
          {when} this key’s account has reached a spending limit, one you set or the one of its
          usage tier. Scoring goes on by itself once the limit lifts, or once you raise yours on{' '}
          {owner.name}’s <OutsideLink to={owner.limits_page.address}>{owner.limits_page.name}</OutsideLink>.
        </p>
      )
    case 'rate-limited':
      // Any other provider's limit on requests has passed by the next batch or two. Google's
      // is lowest for a project with no billing
      // (https://aistudio.google.com/docs/rate-limits, read on 2026-12-25).
      return provider !== 'google' ? null : (
        <p>
          {when} Google was limiting requests on this key. Scoring tries again by itself. If this
          goes on, check that the key’s project has billing set up
          {withItsSteps && ', in step 2 of How to get a key, below'}: Google may refuse one that has
          none in the same way.
        </p>
      )
    case 'billing-or-country':
      return (
        <p>
          {when} {owner.name} refused the request. Either the key’s project has no billing set up,
          {withItsSteps && ' which step 2 of How to get a key, below, puts right,'} or {owner.name}{' '}
          does not serve the country this service asks from. If billing is set up, tell whoever runs this service.
          Scoring tries again by itself.
        </p>
      )
  }
}
