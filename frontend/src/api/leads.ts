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
import { HIGHEST_RANK } from './serviceLimits.ts'

export type LeadsBody =
  paths['/leads/search']['post']['responses'][200]['content']['application/json']

/** One posting that is the person's to act on, as the list or a mark gives it. */
export type Lead = components['schemas']['Lead']

/** A lead on the list, open or closed, with what only the list says of it. */
export type ListedLead = LeadsBody['leads'][number]

export type Workplace = NonNullable<Lead['workplace']>

export type LeadQuery = Required<
  Omit<
    paths['/leads/search']['post']['requestBody']['content']['application/json'],
    'offset'
  >
>

export type LeadSort = LeadQuery['sort']

export const EVERY_LEAD: LeadQuery = {
  company: null,
  place: null,
  workplaces: [],
  published_within_days: null,
  still_weighing: false,
  closed: false,
  sort: 'best',
  by_company: false,
}

/** `weighing` is whether the person is still weighing any job, on this page or not. */
export type LeadsPage = { items: ListedLead[]; total: number; weighing: boolean }

/**
 * For a page of the leads and for one of the marks, which are asked for at the same
 * moment. For each, the service ranks all of a person's open leads, or all that have
 * closed, which on a small database takes seconds for a few thousand.
 */
export const LIST_LIMIT_MS = 15_000

export const WORKPLACE_NAMES: Record<Workplace, string> = {
  remote: 'Remote',
  hybrid: 'Hybrid',
  'on-site': 'On site',
}

const LEAD_FIELDS: Record<keyof Lead, Check> = {
  posting_id: Number.isInteger,
  title: isText,
  company: isText,
  location: orNull(isText),
  url: isText,
  source: isText,
  published_at: orNull(isDate),
  score: orNull(isScore),
  reason: orNull(isText),
  scored_at: orNull(isDate),
  own_fit: orNull(isScore),
  fit: orNull(isFit),
  matches: orNull(isLines),
  gaps: orNull(isLines),
  pay_ask: orNull(Number.isInteger),
  posted_pay_low: orNull(Number.isInteger),
  posted_pay_high: orNull(Number.isInteger),
  workplace: orNull(
    (value) => isText(value) && Object.hasOwn(WORKPLACE_NAMES, value as string),
  ),
  rank: wholeFrom(0, HIGHEST_RANK),
}

const LISTED_FIELDS: Record<Exclude<keyof ListedLead, keyof Lead>, Check> = {
  starred: isYesOrNo,
  quick_apply: orNull(isYesOrNo),
  has_brief: isYesOrNo,
  has_resume: isYesOrNo,
  changed_since_rated: isYesOrNo,
  still_weighing: orNull(isText),
  noted: isYesOrNo,
  keeps_documents: isYesOrNo,
  closed_at: orNull(isDate),
}

/**
 * What is looked for goes in the body and never in the address, which servers write to
 * their logs. Refused, with the rule it breaks, for text the backend does not look for.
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
  const weighing = fields?.weighing
  return Array.isArray(leads) &&
    leads.every(isListedLead) &&
    Number.isInteger(total) &&
    (total as number) >= leads.length &&
    typeof weighing === 'boolean'
    ? { items: leads, total: total as number, weighing }
    : null
}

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
