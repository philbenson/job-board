import { useId } from 'react'
import { type Lead, WORKPLACE_NAMES } from '../../api/leads.ts'
import { HIGHEST_RANK } from '../../api/serviceLimits.ts'
import { Facts } from '../panel/Facts.tsx'
import { dayOfMoment } from '../wording/dayText.ts'
import { grouped } from '../wording/textAndNumbers.ts'
import { fitFacts } from './scoreText.ts'
import { SourceCredit } from './SourceCredit.tsx'
import { isWebAddress } from './webAddress.ts'

export function LeadLink({ lead }: { lead: { title: string; url: string } }) {
  return isWebAddress(lead.url) ? (
    <a href={lead.url} target="_blank" rel="noopener noreferrer">
      {lead.title}
    </a>
  ) : (
    lead.title
  )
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
          lead.published_at !== null && `Published ${dayOfMoment(lead.published_at)}`,
          lead.scored_at !== null && `Rated ${dayOfMoment(lead.scored_at)}`,
        ]}
      />
    </>
  )
}

/**
 * A list whose name is shown and is the list's own too, so a screen reader tells a
 * lead's matches from its gaps.
 */
function NamedLines({ name, lines }: { name: string; lines: string[] | null }) {
  const nameId = useId()
  if (lines === null || lines.length === 0) {
    return null
  }
  return (
    <>
      <p id={nameId}>{name}</p>
      <ul aria-labelledby={nameId}>
        {/* Keyed by place: the contract does not promise lines that differ. */}
        {lines.map((line, place) => (
          <li key={place}>{line}</li>
        ))}
      </ul>
    </>
  )
}

function postedPayWords(low: number | null, high: number | null): string | false {
  if (low !== null && high !== null) {
    return low === high
      ? `Posted pay ${dollars(low)} a year`
      : `Posted pay ${dollars(low)} to ${dollars(high)} a year`
  }
  if (low !== null) {
    return `Posted pay from ${dollars(low)} a year`
  }
  return high !== null && `Posted pay up to ${dollars(high)} a year`
}

function dollars(amount: number): string {
  return `$${grouped(amount)}`
}
