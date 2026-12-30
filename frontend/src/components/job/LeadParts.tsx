import { useId } from 'react'
import { type Lead, WORKPLACE_NAMES } from '../../api/leads.ts'
import { HIGHEST_RANK } from '../../api/serviceLimits.ts'
import { Facts } from '../panel/Facts.tsx'
import { dayOfMoment } from '../wording/dayText.ts'
import { grouped } from '../wording/textAndNumbers.ts'
import { scoreFacts } from './scoreText.ts'
import { SourceCredit } from './SourceCredit.tsx'
import { isWebAddress } from './webAddress.ts'

/** A lead's title, linked to its posting where its address is one a browser may open. */
export function LeadLink({ lead }: { lead: { title: string; url: string } }) {
  return isWebAddress(lead.url) ? (
    <a href={lead.url} target="_blank" rel="noopener noreferrer">
      {lead.title}
    </a>
  ) : (
    lead.title
  )
}

/**
 * What a lead's job is: its title, linked to its posting, its company and its
 * place. The title is a heading of `level`, under the one over its list, and
 * can be given focus, by `jobHeading`.
 */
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
 * How a lead was rated, and what its posting states. A rating made before the
 * details were asked for has none of them, and a posting may state no pay or
 * workplace, so each shows only when there is one.
 */
export function LeadRating({ lead }: { lead: Lead }) {
  return (
    <>
      <Facts
        facts={[
          ...scoreFacts(lead.score, lead.fit),
          // Never "Rank", since a rank in an ordered list reads as a place in it.
          `Overall ${lead.rank} out of ${HIGHEST_RANK}`,
        ]}
      />
      <p>{lead.reason}</p>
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
          `Rated ${dayOfMoment(lead.scored_at)}`,
        ]}
      />
    </>
  )
}

/**
 * A list under its own name, which is shown and is the list's own name too, so
 * a screen reader tells a lead's matches from its gaps. Nothing to list shows
 * nothing.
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

/** The pay a posting states, or false when it states none. */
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
