import {
  type Check,
  fieldsOf,
  isDate,
  isFit,
  isScore,
  isText,
  isYesOrNo,
  orNull,
  wholeFrom,
} from './checks.ts'
import type { components, paths } from './schema.ts'

/** The leads route's body, as the backend's OpenAPI description defines it. */
export type LeadsBody =
  paths['/leads/search']['post']['responses'][200]['content']['application/json']

/** One posting scored for the signed-in person, as the list or a mark gives it. */
export type Lead = components['schemas']['Lead']

/** A lead on the list, open, with what the list says of it beyond what `Lead` holds. */
export type ListedLead = LeadsBody['leads'][number]

/** Where a posting says the work is done. */
export type Workplace = NonNullable<Lead['workplace']>

/** What to look for among the person's leads: which, and in what order. */
export type LeadQuery = Required<
  Omit<
    paths['/leads/search']['post']['requestBody']['content']['application/json'],
    'offset'
  >
>

/** The orders the backend can put leads in. */
export type LeadSort = LeadQuery['sort']

/** Every lead, best first. */
export const EVERY_LEAD: LeadQuery = {
  company: null,
  place: null,
  workplaces: [],
  published_within_days: null,
  sort: 'best',
  by_company: false,
}

/** The backend's longest company and place to look for, in lead_search.py. */
export const MAX_SEARCH_LENGTH = 100

/** Some of the leads a query finds, and how many it finds in all. */
export type LeadsPage = { items: ListedLead[]; total: number }

// The top of the backend's scale for a rank.
const HIGHEST_RANK = 100

/** Each workplace the backend knows, as the page says it. */
export const WORKPLACE_NAMES: Record<Workplace, string> = {
  remote: 'Remote',
  hybrid: 'Hybrid',
  'on-site': 'On site',
}

// One check per field, keyed by the body's own field names, so a field the
// backend adds or renames fails the type check here until it is checked.
const LEAD_FIELDS: Record<keyof Lead, Check> = {
  posting_id: Number.isInteger,
  title: isText,
  company: isText,
  location: orNull(isText),
  url: isText,
  source: isText,
  published_at: orNull(isDate),
  score: isScore,
  reason: isText,
  scored_at: isDate,
  fit: orNull(isFit),
  matches: orNull(isLines),
  gaps: orNull(isLines),
  pay_ask: orNull(Number.isInteger),
  posted_pay_low: orNull(Number.isInteger),
  posted_pay_high: orNull(Number.isInteger),
  // Its own names only, never one every object inherits.
  workplace: orNull(
    (value) => isText(value) && Object.hasOwn(WORKPLACE_NAMES, value as string),
  ),
  rank: wholeFrom(0, HIGHEST_RANK),
}

// What the list says of a lead beyond what `Lead` holds, in the same way.
const LISTED_FIELDS: Record<Exclude<keyof ListedLead, keyof Lead>, Check> = {
  starred: isYesOrNo,
  quick_apply: orNull(isYesOrNo),
  has_brief: isYesOrNo,
  has_resume: isYesOrNo,
  changed_since_rated: isYesOrNo,
}

/**
 * The signed-in person's leads that `query` finds, in the order it asks for,
 * from the `offset`-th on. What is looked for goes in the body and never in
 * the address, which servers write to their logs. "unavailable" for any answer
 * but a 200 with a body inside the contract, and for a failed request. Never
 * rejects; the caller sets the time limit.
 */
export async function readLeads(
  token: string,
  query: LeadQuery,
  offset: number,
  signal: AbortSignal,
): Promise<LeadsPage | 'unavailable'> {
  try {
    const response = await fetch('/api/leads/search', {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ ...query, offset }),
      signal,
    })
    if (response.status !== 200) {
      return 'unavailable'
    }
    const body = fieldsOf<LeadsBody>(await response.json())
    const leads = body?.leads
    const total = body?.total
    if (!Array.isArray(leads) || !leads.every(isListedLead)) {
      return 'unavailable'
    }
    return Number.isInteger(total) && (total as number) >= leads.length
      ? { items: leads, total: total as number }
      : 'unavailable'
  } catch {
    return 'unavailable'
  }
}

/** Whether a value is a lead the page can show. */
export function isLead(value: unknown): value is Lead {
  if (typeof value !== 'object' || value === null) {
    return false
  }
  const fields = value as Partial<Record<keyof Lead, unknown>>
  return Object.entries(LEAD_FIELDS).every(([name, check]) =>
    check(fields[name as keyof Lead]),
  )
}

function isListedLead(value: unknown): value is ListedLead {
  const fields = fieldsOf<ListedLead>(value)
  return (
    isLead(value) &&
    Object.entries(LISTED_FIELDS).every(([name, check]) =>
      check(fields?.[name as keyof typeof LISTED_FIELDS]),
    )
  )
}

function isLines(value: unknown): boolean {
  return Array.isArray(value) && value.every(isText)
}
