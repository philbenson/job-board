import type { ReactNode } from 'react'
import type { LeadQuery, LeadSort, ListedLead } from '../../api/leads.ts'
import { LeadDocuments } from '../job/LeadDocuments.tsx'
import { LeadNote } from '../job/LeadNote.tsx'
import { LeadName, LeadRating } from '../job/LeadParts.tsx'
import { dayOfJob, isOwnJob } from '../job/ownJob.ts'
import type { WritingBeside } from '../job/writingBeside.ts'
import { NoLongerListed } from '../panel/NoLongerListed.tsx'

// The board gives the date of the last change and not what changed, which may be too
// little for a reader to notice, so this says no more. Of the boards, only Greenhouse
// gives that date, so nothing is said of a posting from another.
const CHANGED_SINCE =
  'Its job board says this posting was changed after it was rated. The rating was made from the earlier version.'
const CHANGED_BY_THEM =
  'You changed this job after it was rated. The rating was made from what it said before.'

// Said only while the list holds a job that it is true of.
const BEFORE_RATED = 'A job that you added is listed before it is rated.'
const WITH_NO_RATING = 'A job with no rating counts as a 3 out of 5, or as the fit that you gave it.'
const WITH_A_NOTE =
  'The pay and the office days that you noted beside a job count where no rating gives them.'

// Said once above the closed jobs, since the service does not say of a job which of these
// closed it.
const WHAT_CLOSED_MEANS =
  'A job closes here when its board no longer lists it, or when you close one that you added. It closes too when its posting’s own end date has passed, or once no pasted link names its board, if this service reads that board for no other reason. The employer may then still take applications.'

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
 * The leads in their order, each with what `children` gives it under its rating, or
 * each company's under its name when they were asked for so. `children` is told the
 * level of the lead's heading.
 */
export function LeadList({
  leads,
  isGone,
  query,
  beside,
  children,
}: {
  leads: ListedLead[]
  isGone: (id: number) => boolean
  query: LeadQuery
  beside: (lead: ListedLead) => WritingBeside
  children: (lead: ListedLead, level: 'h3' | 'h4') => ReactNode
}) {
  const { name, note } = ORDERS[query.sort]
  const jobs = query.closed ? 'Your closed jobs' : 'Your leads'
  const unrated = leads.some((lead) => lead.score === null)
  const goesByRatings = query.sort !== 'newest'
  const items = (some: ListedLead[], level: 'h3' | 'h4') =>
    some.map((lead) => (
      <li key={lead.posting_id}>
        <LeadName lead={lead} level={level} />
        {isOwnJob(lead) && <p>You added this job yourself.</p>}
        {isGone(lead.posting_id) && <NoLongerListed />}
        <LeadRating lead={lead} />
        {lead.changed_since_rated && <p>{isOwnJob(lead) ? CHANGED_BY_THEM : CHANGED_SINCE}</p>}
        {lead.closed_at === null ? (
          <LeadForm quick={lead.quick_apply} />
        ) : (
          <p>Closed since {dayOfJob(lead, lead.closed_at)}</p>
        )}
        <LeadNote lead={lead} listed={lead} under={level} beside={beside(lead)} />
        <LeadDocuments lead={lead} listed={lead} under={level} beside={beside(lead)} />
        {children(lead, level)}
      </li>
    ))
  return (
    <>
      <p>
        A lead is rated against your profile and its posting as they are when
        it is scored. A change to your profile applies to postings rated after
        it. A posting that is reworded later is not rated again. The posted pay
        is what the model read in the posting, so check it there.
        {unrated && ` ${BEFORE_RATED}`}
      </p>
      {/* How many are rated in a day is said by `dailyLimit` in
          src/components/modelKey/modelKeyWords.ts, from what the service sends. */}
      {query.closed ? (
        <p>{WHAT_CLOSED_MEANS}</p>
      ) : (
        <p>
          Newer postings are rated first; older ones follow on later runs while
          there is room.
        </p>
      )}
      <p>
        Starred leads come first. {note}
        {query.by_company && ' Each company stands where its first lead does.'}
        {goesByRatings && unrated && ` ${WITH_NO_RATING}`}
        {goesByRatings && leads.some((lead) => lead.noted) && ` ${WITH_A_NOTE}`}
      </p>
      {query.by_company ? (
        <ul aria-label={`${jobs} by company, ${name}`}>
          {companiesOf(leads).map(([first, ...others]) => (
            // By company, as a star or a mark can change which lead is first.
            <li key={first.company}>
              <h3>{first.company}</h3>
              <ol aria-label={`${first.company}, ${name}`}>{items([first, ...others], 'h4')}</ol>
            </li>
          ))}
        </ul>
      ) : (
        <ol aria-label={`${jobs}, ${name}`}>{items(leads, 'h3')}</ol>
      )}
    </>
  )
}

/**
 * What applying asks for, as far as the job board's own form tells. An unknown form is
 * said, so that it is told apart from one that asks for more, of which nothing is said.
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
