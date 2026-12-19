import { askWithin } from './askWithin.ts'
import type { paths } from './schema.ts'

type ReadOperation = paths['/lead-weights']['get']
type SaveOperation = paths['/lead-weights']['put']

/** The weights the person's leads are ranked by, and the defaults, as the backend answers them. */
export type LeadWeightsBody = ReadOperation['responses'][200]['content']['application/json']

/** One whole number from 0 to 100 for each part of a lead's rank. */
export type Weights = SaveOperation['requestBody']['content']['application/json']

/** A part of a lead's rank. */
export type Part = keyof Weights

/** The backend's refusal of weights that break one of its rules. */
export type WeightsRefusalBody = SaveOperation['responses'][422]['content']['application/json']

type Failure = 'unavailable' | 'aborted'

export type LeadWeightsRead = ({ kind: 'loaded' } & LeadWeightsBody) | Failure

/** The first rule the weights broke, and the part it is about; null when it is about them all. */
export type WeightsRefused = { kind: 'refused'; message: string; part: Part | null }

export type LeadWeightsSave = ({ kind: 'saved' } & LeadWeightsBody) | WeightsRefused | Failure

// Both routes read or write one row, as the profile's do.
export const LEAD_WEIGHTS_TIMEOUT_MS = 5_000

export const MAX_WEIGHT = 100 // the backend's MAX_WEIGHT

// Keyed by part, so a part the backend adds fails the type check here.
const PARTS: Record<Part, true> = { fit: true, newness: true, pay: true, place: true }

/**
 * Reads the signed-in person's weights, the defaults before their first save.
 * Resolves to them only for a 200 of the contract's shape; to "unavailable"
 * for any other answer, a failed request or no answer within
 * LEAD_WEIGHTS_TIMEOUT_MS; and to "aborted" for the caller's abort. Never
 * rejects.
 */
export function fetchLeadWeights(token: string, signal?: AbortSignal): Promise<LeadWeightsRead> {
  return askWithin(LEAD_WEIGHTS_TIMEOUT_MS, signal, async (requestSignal) => {
    try {
      const response = await fetch('/api/lead-weights', {
        headers: { Authorization: `Bearer ${token}` },
        signal: requestSignal,
      })
      const body = await weightsFrom(response)
      return body === 'unavailable' ? body : { kind: 'loaded', ...body }
    } catch {
      return 'unavailable'
    }
  })
}

/**
 * Replaces all four of the signed-in person's weights. Resolves to them as
 * stored for a 200; to the first rule they broke for a 422; and like
 * fetchLeadWeights otherwise. Never rejects.
 */
export function saveLeadWeights(
  token: string,
  weights: Weights,
  signal?: AbortSignal,
): Promise<LeadWeightsSave> {
  return askWithin(LEAD_WEIGHTS_TIMEOUT_MS, signal, async (requestSignal) => {
    try {
      const response = await fetch('/api/lead-weights', {
        method: 'PUT',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify(weights),
        signal: requestSignal,
      })
      if (response.status === 422) {
        return refusedFrom(await response.json())
      }
      const body = await weightsFrom(response)
      return body === 'unavailable' ? body : { kind: 'saved', ...body }
    } catch {
      return 'unavailable'
    }
  })
}

async function weightsFrom(response: Response): Promise<LeadWeightsBody | 'unavailable'> {
  if (response.status !== 200) {
    return 'unavailable'
  }
  const body: unknown = await response.json()
  if (typeof body !== 'object' || body === null) {
    return 'unavailable'
  }
  const { weights, defaults } = body as Partial<Record<keyof LeadWeightsBody, unknown>>
  return areWeights(weights) && areWeights(defaults) ? { weights, defaults } : 'unavailable'
}

// Exactly the parts this page knows: with one more, the shares it shows would
// be wrong and its save would be refused, until a reload brings the newer page.
function areWeights(value: unknown): value is Weights {
  return (
    typeof value === 'object' &&
    value !== null &&
    Object.keys(value).length === Object.keys(PARTS).length &&
    Object.entries(value).every(([part, weight]) => isPart(part) && isWeight(weight))
  )
}

function isWeight(value: unknown): boolean {
  return Number.isInteger(value) && Number(value) >= 0 && Number(value) <= MAX_WEIGHT
}

// One of the record's own keys, never one every object inherits.
function isPart(value: unknown): value is Part {
  return typeof value === 'string' && Object.hasOwn(PARTS, value)
}

function refusedFrom(body: unknown): WeightsRefused | 'unavailable' {
  if (typeof body !== 'object' || body === null) {
    return 'unavailable'
  }
  const { detail } = body as Partial<Record<keyof WeightsRefusalBody, unknown>>
  const first: unknown = Array.isArray(detail) ? detail[0] : undefined
  if (typeof first !== 'object' || first === null) {
    return 'unavailable'
  }
  type Problem = NonNullable<WeightsRefusalBody['detail']>[number]
  const { msg, loc } = first as Partial<Record<keyof Problem, unknown>>
  if (typeof msg !== 'string' || msg === '') {
    return 'unavailable'
  }
  // A rule about one part is placed at ["body", the part].
  const part: unknown = Array.isArray(loc) && loc[0] === 'body' ? loc[1] : undefined
  return { kind: 'refused', message: msg, part: isPart(part) ? part : null }
}
