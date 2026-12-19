import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { MAX_WEIGHT } from '../api/leadWeights.ts'
import { MAX_LEADS_PER_DAY, MAX_PAY_USD, MAX_YEARS } from './profileLimits.ts'

type Schema = { properties: Record<string, { maximum?: number }> }
type Description = { components: { schemas: Record<string, Schema> } }

// Read as the test runs, never imported: the container image type-checks this
// folder without the backend's beside it.
const path = `${import.meta.dirname}/../../../backend/openapi.json`
const { schemas } = (JSON.parse(readFileSync(path, 'utf8')) as Description).components

describe("the page's copies of the backend's number limits", () => {
  it.each([
    ['Pay', 'floor_usd', MAX_PAY_USD],
    ['Pay', 'ask_usd', MAX_PAY_USD],
    ['Skill', 'years', MAX_YEARS],
    ['Pace', 'leads_per_day', MAX_LEADS_PER_DAY],
    ['LeadWeights', 'fit', MAX_WEIGHT],
    ['LeadWeights', 'newness', MAX_WEIGHT],
    ['LeadWeights', 'pay', MAX_WEIGHT],
    ['LeadWeights', 'place', MAX_WEIGHT],
  ])('hold %s.%s to the largest number the API takes', (schema, field, copy) => {
    expect(schemas[schema]?.properties[field]?.maximum).toBe(copy)
  })
})
