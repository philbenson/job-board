import { type Check, isDay, isPageAddress, isText, passes, wholeFrom } from './checks.ts'
import type { paths } from './schema.ts'

/** The providers whose keys a person can save, and the most a day asks of a key. */
export type ModelProvidersBody =
  paths['/model-providers']['get']['responses'][200]['content']['application/json']

/** One of them: its own pages, the model asked, and about what a key of it is billed. */
export type ModelProvider = ModelProvidersBody['providers'][number]

/** The name the service knows a provider by. */
export type ProviderCode = ModelProvider['code']

/** Whole US cents, estimates all. */
export type LikelyCosts = ModelProvider['costs']

type ProvidersPage = ModelProvider['keys_page']

export type ModelProvidersRead = { offered: ModelProvidersBody } | 'unavailable'

// Keyed by code, so one the backend adds fails the type check here.
const CODES: Record<ProviderCode, true> = { anthropic: true, openai: true, google: true }

const isCents = wholeFrom(0, Number.MAX_SAFE_INTEGER)
const isCount = wholeFrom(1, Number.MAX_SAFE_INTEGER)

const PAGE_FIELDS: Record<keyof ProvidersPage, Check> = { name: isText, address: isPageAddress }

const COST_FIELDS: Record<keyof LikelyCosts, Check> = {
  hundred_ratings: isCents,
  interview: isCents,
  question: isCents,
  longest_question: isCents,
  brief: isCents,
  longest_brief: isCents,
  tailored_resume: isCents,
  longest_tailored_resume: isCents,
  longest_day: isCents,
}

const isPage: Check = (value) => passes(value, PAGE_FIELDS)

const PROVIDER_FIELDS: Record<keyof ModelProvider, Check> = {
  code: isProviderCode,
  name: isText,
  model: isText,
  keys_page: isPage,
  turn_off_page: isPage,
  limits_page: isPage,
  usage_page: isPage,
  prices_page: isPage,
  prices_read_on: isDay,
  costs: (value) => passes(value, COST_FIELDS),
}

const OFFERED_FIELDS: Record<keyof ModelProvidersBody, Check> = {
  providers: (value) =>
    Array.isArray(value) && value.every((provider) => passes(provider, PROVIDER_FIELDS)),
  ratings_a_day: isCount,
  questions_a_day: isCount,
  briefs_a_day: isCount,
  tailored_resumes_a_day: isCount,
}

/** Whether a value is the code of a provider this page knows. */
export function isProviderCode(value: unknown): value is ProviderCode {
  // One of the record's own keys, never one every object inherits.
  return typeof value === 'string' && Object.hasOwn(CODES, value)
}

/**
 * The providers a person can choose between: "unavailable" for a failed request
 * and for any answer outside the contract, which holds one that lacks a provider
 * this page knows. Never rejects; the caller sets the time limit.
 */
export async function readModelProviders(
  token: string,
  signal: AbortSignal,
): Promise<ModelProvidersRead> {
  try {
    const response = await fetch('/api/model-providers', {
      headers: { Authorization: `Bearer ${token}` },
      signal,
    })
    if (response.status !== 200) {
      return 'unavailable'
    }
    const body: unknown = await response.json()
    return isOffered(body) ? { offered: body } : 'unavailable'
  } catch {
    return 'unavailable'
  }
}

/** The provider of a code, which every answer that was read has. */
export function providerOf({ providers }: ModelProvidersBody, code: ProviderCode): ModelProvider {
  const found = providers.find((provider) => provider.code === code)
  if (found === undefined) {
    throw new Error(`the service offers no provider ${code}`)
  }
  return found
}

function isOffered(body: unknown): body is ModelProvidersBody {
  if (!passes(body, OFFERED_FIELDS)) {
    return false
  }
  const { providers } = body as ModelProvidersBody
  return Object.keys(CODES).every((code) => providers.some((each) => each.code === code))
}
