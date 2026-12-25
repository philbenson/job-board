import { type Check, isDay, isPageAddress, isText, orNull, passes, wholeFrom } from './checks.ts'
import { type GetToken, type Outcome, request } from './request.ts'
import type { paths } from './schema.ts'

/** What the person's key was used for lately, as the backend answers it. */
export type UsageBody = paths['/usage']['get']['responses'][200]['content']['application/json']

/** What the requests for one purpose to one model came to. */
export type UsageLine = UsageBody['lines'][number]

/** A provider whose published prices some of the costs were worked out from. */
export type PricedBy = UsageBody['priced_by'][number]

/** What the person's key is used for. */
export type Purpose = UsageLine['purpose']

// Keyed by purpose, so one the backend adds fails the type check here.
const PURPOSES: Record<Purpose, true> = {
  scoring: true,
  interview: true,
  questions: true,
  briefs: true,
  resumes: true,
}

const isCount = wholeFrom(0, Number.MAX_SAFE_INTEGER)

const LINE_FIELDS: Record<keyof UsageLine, Check> = {
  // One of the record's own keys, never one every object inherits.
  purpose: (value) => typeof value === 'string' && Object.hasOwn(PURPOSES, value),
  model: isText,
  calls: isCount,
  input_tokens: isCount,
  cache_read_tokens: isCount,
  cache_write_tokens: isCount,
  output_tokens: isCount,
  estimated_cents: orNull(isCount),
}

const PRICED_BY_FIELDS: Record<keyof PricedBy, Check> = {
  name: isText,
  prices_read_on: isDay,
  usage_page: isPageAddress,
}

const USAGE_FIELDS: Record<keyof UsageBody, Check> = {
  days: isCount,
  lines: (value) => Array.isArray(value) && value.every((line) => passes(line, LINE_FIELDS)),
  estimated_cents: orNull(isCount),
  some_costs_missing: (value) => typeof value === 'boolean',
  priced_by: (value) =>
    Array.isArray(value) && value.every((provider) => passes(provider, PRICED_BY_FIELDS)),
  counted_since: orNull(isDay),
}

/**
 * Reads what the signed-in person's key was used for lately, and about what it
 * cost.
 */
export function fetchUsage(
  getToken: GetToken,
  signal?: AbortSignal,
): Promise<Outcome<{ usage: UsageBody }>> {
  return request({
    getToken,
    path: '/usage',
    signal,
    read: (status, body) => (status === 200 && isUsage(body) ? { usage: body } : null),
  })
}

function isUsage(body: unknown): body is UsageBody {
  return passes(body, USAGE_FIELDS)
}
