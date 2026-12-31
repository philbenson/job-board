import { type Lead, WORKPLACE_NAMES } from '../../api/leads.ts'
import { HIGHEST_RANK } from '../../api/serviceLimits.ts'
import { Facts } from '../panel/Facts.tsx'
import { dayOfMoment } from '../wording/dayText.ts'
import { NamedLines } from './NamedLines.tsx'
import { dayOfJob } from './ownJob.ts'
import { dollars, postedPayWords } from './payText.ts'
import { fitFacts } from './scoreText.ts'
import { SourceCredit } from './SourceCredit.tsx'
import { WebLink } from './WebLink.tsx'

export function LeadLink({ lead }: { lead: { title: string; url: string } }) {
  return <WebLink to={lead.url}>{lead.title}</WebLink>
}

/** The title can be given focus, by `jobHeading`. */
export function LeadName({ lead, level: Heading = 'h3' }: { lead: Lead; level?: 'h3' | 'h4' }) {
  return (
    <>
      <Heading tabIndex={-1}>
        <LeadLink lead={lead} />
      </Heading>
      <p>
        {lead.location === null
          ? lead.company
          : `${lead.company} · ${lead.location}`}
      </p>
      <SourceCredit posting={lead} />
    </>
  )
}

/**
 * How a lead was rated, and what its posting states. A job may have no rating, one made
 * before the details were asked for has none of them, and a posting may state no pay or
 * workplace. So each shows only when there is one.
 */
export function LeadRating({ lead }: { lead: Lead }) {
  return (
    <>
      {lead.score === null && <p>This job has no rating.</p>}
      <Facts
        facts={[
          ...fitFacts(lead),
          // Never "Rank", since a rank in an ordered list reads as a place in it.
          `Overall ${lead.rank} out of ${HIGHEST_RANK}`,
        ]}
      />
      {lead.reason !== null && <p>{lead.reason}</p>}
      <NamedLines name="Matches" lines={lead.matches} />
      <NamedLines name="Gaps" lines={lead.gaps} />
      <Facts
        facts={[
          lead.workplace !== null && WORKPLACE_NAMES[lead.workplace],
          postedPayWords(lead.posted_pay_low, lead.posted_pay_high),
          lead.pay_ask !== null && `Ask for ${dollars(lead.pay_ask)} a year`,
        ]}
      />
      <Facts
        facts={[
          lead.published_at !== null && `Published ${dayOfJob(lead, lead.published_at)}`,
          lead.scored_at !== null && `Rated ${dayOfMoment(lead.scored_at)}`,
        ]}
      />
    </>
  )
}
