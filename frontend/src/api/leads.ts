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
import { refusalIn } from './refusals.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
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

/**
 * The longest wait for a page of the leads, and for one of the marks, which the
 * page asks for at the same moment. For each page the service ranks all of a
 * person's open leads, which on a small database takes seconds for a few thousand.
 */
export const LIST_LIMIT_MS = 15_000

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
 * the address, which servers write to their logs. Refused, with the rule it
 * breaks, for text the backend does not look for.
 */
export function readLeads(
  getToken: GetToken,
  query: LeadQuery,
  offset: number,
  signal: AbortSignal,
): Promise<Outcome<LeadsPage | Refused>> {
  return request<LeadsPage | Refused>({
    getToken,
    path: '/leads/search',
    method: 'POST',
    onlyReads: true,
    json: { ...query, offset },
    signal,
    limitMs: LIST_LIMIT_MS,
    read: (status, body) => (status === 200 ? pageIn(body) : refusalIn(status, body)),
  })
}

function pageIn(body: unknown): LeadsPage | null {
  const fields = fieldsOf<LeadsBody>(body)
  const leads = fields?.leads
  const total = fields?.total
  return Array.isArray(leads) &&
    leads.every(isListedLead) &&
    Number.isInteger(total) &&
    (total as number) >= leads.length
    ? { items: leads, total: total as number }
    : null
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
