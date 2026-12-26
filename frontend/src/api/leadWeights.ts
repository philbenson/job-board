import { MAX_WEIGHT } from './serviceLimits.ts'
import { firstProblem } from './refusals.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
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

/** A refusal that says which part's rule was broken; null when it is about them all. */
export type WeightsRefused = Refused & { part: Part | null }

// Keyed by part, so a part the backend adds fails the type check here.
const PARTS: Record<Part, true> = { fit: true, newness: true, pay: true, place: true }

/** Reads the signed-in person's weights, the defaults before their first save. */
export function fetchLeadWeights(
  getToken: GetToken,
  signal?: AbortSignal,
): Promise<Outcome<LeadWeightsBody>> {
  return request({
    getToken,
    path: '/lead-weights',
    signal,
    read: (status, body) => (status === 200 ? weightsFrom(body) : null),
  })
}

/** Replaces all four of the signed-in person's weights, which come back as stored. */
export function saveLeadWeights(
  getToken: GetToken,
  weights: Weights,
  signal?: AbortSignal,
): Promise<Outcome<LeadWeightsBody | WeightsRefused>> {
  return request<LeadWeightsBody | WeightsRefused>({
    getToken,
    path: '/lead-weights',
    method: 'PUT',
    json: weights,
    signal,
    read: (status, body) => {
      if (status === 422) {
        return refusedFrom(body)
      }
      return status === 200 ? weightsFrom(body) : null
    },
  })
}

function weightsFrom(body: unknown): LeadWeightsBody | null {
  if (typeof body !== 'object' || body === null) {
    return null
  }
  const { weights, defaults } = body as Partial<Record<keyof LeadWeightsBody, unknown>>
  return areWeights(weights) && areWeights(defaults) ? { weights, defaults } : null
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

function refusedFrom(body: unknown): WeightsRefused | null {
  const problem = firstProblem(body)
  if (problem === null) {
    return null
  }
  const { says, at } = problem
  // A rule about one part is placed at ["body", the part].
  const part: unknown = Array.isArray(at) && at[0] === 'body' ? at[1] : undefined
  return { refused: says, part: isPart(part) ? part : null }
}
