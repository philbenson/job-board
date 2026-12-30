import type { ReactNode } from 'react'
import type { ModelProvider, ModelProvidersBody } from '../../api/modelProviders.ts'
import { OutsideLink } from '../controls/OutsideLink.tsx'
import { dayText } from '../wording/dayText.ts'
import { costText, longestDayText } from './costText.ts'

/** What every provider's steps are given: what is offered, and which of it they are for. */
export type StepsProps = { offered: ModelProvidersBody; provider: ModelProvider }

/** A monthly limit to start with, in US dollars. */
export const EXAMPLE_LIMIT_USD = 10

/** What a key is, before any step. `model` names whom it asks, as a person knows it. */
export function WhatAKeyIs({ model }: { model: string }) {
  return (
    <p>
      An API key is a long code that lets this app ask {model} to work for you, on your bill.
      Treat it like a password: anyone who has it can spend your money. This app keeps it sealed,
      and shows only its last four characters.
    </p>
  )
}

/** The last step, which is the same whichever provider made the key. `more` is what one adds. */
export function CopyTheKey({ provider, more }: { provider: ModelProvider; more?: ReactNode }) {
  return (
    <li>
      <strong>Copy the key straight here.</strong> {more} Copy it, paste it into the box above,
      marked {provider.name} API key, and save it. If you have a key saved already, Replace shows
      the box. Keep no other copy: if your browser offers to save it, say no, and if you lose the
      key, make another.
    </li>
  )
}

/**
 * About what a key of the provider is billed, by the service's own estimates.
 * `stops` says what at the provider does stop at an amount of money, which this
 * app does not.
 */
export function KeyCosts({ offered, provider, stops }: StepsProps & { stops: ReactNode }) {
  const { costs, prices_page } = provider
  const centsADay = (costs.hundred_ratings * offered.ratings_a_day) / 100
  const days = Math.floor((EXAMPLE_LIMIT_USD * 100) / centsADay)
  return (
    <>
      <p>
        What it costs is an estimate, worked out from {provider.name}’s prices on{' '}
        {dayText(provider.prices_read_on)}. Your own bill can be lower or higher.
      </p>
      <ul>
        <li>
          About {costText(costs.hundred_ratings)} to rate 100 postings. Up to{' '}
          {offered.ratings_a_day} are rated in a day, so a monthly limit of ${EXAMPLE_LIMIT_USD}{' '}
          can be gone in {days} {days === 1 ? 'day' : 'days'}.
        </li>
        <li>
          About {costText(costs.interview)} for one interview. A long one costs more, since all
          that was said is sent again with each question. This app does not limit how many you
          start.
        </li>
        <li>
          About {costText(costs.question)} for most questions about your leads, and about{' '}
          {costText(costs.longest_question)} for the longest. You can ask {offered.questions_a_day}{' '}
          in any 24 hours.
        </li>
        <li>
          About {costText(costs.brief)} for most briefs about a job, and about{' '}
          {costText(costs.longest_brief)} for the longest. You can ask for {offered.briefs_a_day}{' '}
          in any 24 hours.
        </li>
        <li>
          About {costText(costs.tailored_resume)} for most resumes tailored for a job, and about{' '}
          {costText(costs.longest_tailored_resume)} for the longest. You can ask for{' '}
          {offered.tailored_resumes_a_day} in any 24 hours.
        </li>
        <li>
          About {longestDayText(costs.longest_day)} for a day of scoring if your profile and every
          posting were as long as this app allows. It can be more: this app does not stop at an
          amount of money, {stops}.
        </li>
      </ul>
      <p>
        See {provider.name}’s <OutsideLink to={prices_page.address}>{prices_page.name}</OutsideLink>. The
        model this app uses is {provider.model}.
      </p>
    </>
  )
}

/** That a key the provider said nothing clear of may be a good one, so nobody makes another. */
export function NotConfirmed({ provider }: { provider: ModelProvider }) {
  return (
    <li>
      If a key is not confirmed, {provider.name} gave no clear answer about it: save the same key
      again later.
    </li>
  )
}

/**
 * Everything that runs on the key and stops at a limit of the provider's, once for
 * all of them: a new kind of writing is named here. `own` is what the provider calls
 * the limit the person sets, and `tier` what is said of the one it sets itself.
 */
export function WhatALimitStops({
  provider,
  own,
  tier,
}: {
  provider: ModelProvider
  own: string
  tier: string
}) {
  return (
    <li>
      If the interview, a question about your leads, a brief or a tailored resume stops and nothing
      here says why, you may have reached your own {own} (step 3), or the one {provider.name} sets
      for your account’s usage tier, which you cannot raise in step 3 and which {tier}.
    </li>
  )
}

/** That a key taken out of this app still works, and the provider's page that ends it. */
export function NoLongerUsed({ provider }: { provider: ModelProvider }) {
  return (
    <li>
      If you no longer use a key, turn it off on {provider.name}’s{' '}
      <OutsideLink to={provider.turn_off_page.address}>{provider.turn_off_page.name}</OutsideLink>:
      removing or replacing it here does not, and until then it can still spend your money.
    </li>
  )
}

/** The day the steps were read against the provider's own pages, as the page shows it. */
export function StepsReadOn({ provider, day }: { provider: ModelProvider; day: string }) {
  return (
    <p>
      These steps were read from {provider.name}’s pages on {day}. {provider.name} may have changed
      its pages since.
    </p>
  )
}
