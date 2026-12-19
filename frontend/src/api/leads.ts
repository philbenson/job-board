import { askWithin } from './askWithin.ts'
import type { paths } from './schema.ts'

/** The leads route's body, as the backend's OpenAPI description defines it. */
export type LeadsBody =
  paths['/leads']['get']['responses'][200]['content']['application/json']

/** One open posting scored for the signed-in person. */
export type Lead = LeadsBody['leads'][number]

/** Where a posting says the work is done. */
export type Workplace = NonNullable<Lead['workplace']>

/** The person's best leads, best first, and how many they have in all. */
export type Loaded = { kind: 'loaded'; leads: Lead[]; total: number }

export type LeadsRead = Loaded | 'unavailable' | 'aborted'

// The backend checks a token without a network call and reads one person's
// scored rows, so a reply slower than this is treated as no reply at all.
const LEADS_TIMEOUT_MS = 5_000

// The backend's scale, which it holds the score to.
const LOWEST_SCORE = 1
const HIGHEST_SCORE = 5
const HIGHEST_FIT = 100
const HIGHEST_RANK = 100

/** Each workplace the backend knows, as the page says it. */
export const WORKPLACE_NAMES: Record<Workplace, string> = {
  remote: 'Remote',
  hybrid: 'Hybrid',
  'on-site': 'On site',
}

type Check = (value: unknown) => boolean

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
  score: wholeFrom(LOWEST_SCORE, HIGHEST_SCORE),
  reason: isText,
  scored_at: isDate,
  fit: orNull(wholeFrom(0, HIGHEST_FIT)),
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

/**
 * Reads the signed-in person's leads. Resolves to them only when the service
 * answers exactly 200 with leads of the expected shape and a total no smaller
 * than the leads it sent; any other answer, a failed request, or no answer
 * within LEADS_TIMEOUT_MS resolves to "unavailable", and the caller's abort
 * to "aborted". Never rejects.
 */
export function fetchLeads(
  token: string,
  signal?: AbortSignal,
): Promise<LeadsRead> {
  return askWithin(LEADS_TIMEOUT_MS, signal, async (requestSignal) => {
    try {
      const response = await fetch('/api/leads', {
        headers: { Authorization: `Bearer ${token}` },
        signal: requestSignal,
      })
      if (response.status !== 200) {
        return 'unavailable'
      }
      return loadedFrom(await response.json())
    } catch {
      return 'unavailable'
    }
  })
}

function loadedFrom(body: unknown): Loaded | 'unavailable' {
  if (typeof body !== 'object' || body === null) {
    return 'unavailable'
  }
  // Every field may be missing or of any type until checked; naming the field
  // through the body's type ties it to the backend's name for it.
  const { leads, total } = body as Partial<Record<keyof LeadsBody, unknown>>
  if (!Array.isArray(leads) || !leads.every(isLead)) {
    return 'unavailable'
  }
  if (!Number.isInteger(total) || (total as number) < leads.length) {
    return 'unavailable'
  }
  return { kind: 'loaded', leads, total: total as number }
}

function isLead(value: unknown): value is Lead {
  if (typeof value !== 'object' || value === null) {
    return false
  }
  const fields = value as Partial<Record<keyof Lead, unknown>>
  return Object.entries(LEAD_FIELDS).every(([name, check]) =>
    check(fields[name as keyof Lead]),
  )
}

function isText(value: unknown): boolean {
  return typeof value === 'string'
}

function isLines(value: unknown): boolean {
  return Array.isArray(value) && value.every(isText)
}

function orNull(check: Check): Check {
  return (value) => value === null || check(value)
}

function wholeFrom(lowest: number, highest: number): Check {
  return (value) =>
    Number.isInteger(value) && (value as number) >= lowest && (value as number) <= highest
}

// A date the page can format: text that parses as one.
function isDate(value: unknown): boolean {
  return typeof value === 'string' && !Number.isNaN(Date.parse(value))
}
