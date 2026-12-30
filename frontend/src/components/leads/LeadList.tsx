import type { ReactNode } from 'react'
import type { LeadQuery, LeadSort, ListedLead } from '../../api/leads.ts'
import { LeadName, LeadRating } from '../job/LeadParts.tsx'

// What is known and no more: a date of the last change, which may be one that no
// reader would notice. Only Greenhouse gives it, so of the rest nothing is said.
const CHANGED_SINCE =
  'Its job board says this posting was changed after it was rated. The rating was made from the earlier version.'

// The list's name, and what its order goes by after the starred leads.
const ORDERS: Record<LeadSort, { name: string; note: string }> = {
  best: {
    name: 'best first',
    // Unlike the ratings, the order is worked out again at each read.
    note: 'The order follows your weights, and the pay and places in your profile, as they were when this list last loaded.',
  },
  newest: {
    name: 'newest first',
    note: 'The order goes by the date each posting gives. Those that give none come last.',
  },
  pay: {
    name: 'highest posted pay first',
    note: 'The order goes by the most each posting says it pays. Those that state no pay come last.',
  },
}

/**
 * The leads in their order, each with what `children` gives it under its
 * rating, or each company's under its name when they were asked for so.
 * `children` is told the level of the lead's heading.
 */
export function LeadList({
  leads,
  query,
  children,
}: {
  leads: ListedLead[]
  query: LeadQuery
  children: (lead: ListedLead, level: 'h3' | 'h4') => ReactNode
}) {
  const { name, note } = ORDERS[query.sort]
  const items = (some: ListedLead[], level: 'h3' | 'h4') =>
    some.map((lead) => (
      <li key={lead.posting_id}>
        <LeadName lead={lead} level={level} />
        <LeadRating lead={lead} />
        {lead.changed_since_rated && <p>{CHANGED_SINCE}</p>}
        <LeadForm quick={lead.quick_apply} />
        {children(lead, level)}
      </li>
    ))
  return (
    <>
      {/* Scoring rates each posting once per person, so a change of profile
          or of a posting re-scores nothing already rated. */}
      <p>
        Each lead was rated against your profile and its posting as they were
        when the lead was scored. A change to your profile applies to postings
        rated after it. A posting that its employer rewords is not rated again.
        The posted pay is what the model read in the posting, so check it there.
      </p>
      {/* How many are rated in a day is said by `dailyLimit` in
          src/components/modelKey/modelKeyWords.ts, from what the service sends. */}
      <p>
        Newer postings are rated first; older ones follow on later runs while
        there is room.
      </p>
      <p>
        Starred leads come first. {note}
        {query.by_company && ' Each company stands where its first lead does.'}
      </p>
      {query.by_company ? (
        <ul aria-label={`Your leads by company, ${name}`}>
          {companiesOf(leads).map(([first, ...others]) => (
            // By company, as a star or a mark can change which lead is first.
            <li key={first.company}>
              <h3>{first.company}</h3>
              <ol aria-label={`${first.company}, ${name}`}>{items([first, ...others], 'h4')}</ol>
            </li>
          ))}
        </ul>
      ) : (
        <ol aria-label={`Your leads, ${name}`}>{items(leads, 'h3')}</ol>
      )}
    </>
  )
}

/**
 * What applying asks for, as far as the job board's own form tells. Null is an
 * unknown form, which is said, so that it is told apart from one that asks for
 * more, of which nothing is said.
 */
function LeadForm({ quick }: { quick: boolean | null }) {
  if (quick === null) {
    return <p>It is not known how long the application form is.</p>
  }
  return (
    quick && (
      <p>
        <span className="tag">Quick apply</span>
        <span className="visually-hidden">, at most one short written answer</span>
      </p>
    )
  )
}

/**
 * Each company's leads, in the order of its first. The backend keeps them
 * together, but a lead whose place in the order changed between the reads of
 * two pages can come again after another company's.
 */
function companiesOf(leads: ListedLead[]): [ListedLead, ...ListedLead[]][] {
  const companies = new Map<string, [ListedLead, ...ListedLead[]]>()
  for (const lead of leads) {
    const others = companies.get(lead.company)
    if (others === undefined) {
      companies.set(lead.company, [lead])
    } else {
      others.push(lead)
    }
  }
  return [...companies.values()]
}
