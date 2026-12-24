import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import {
  CHARACTERS_A_TOKEN,
  HUNDRED_RATINGS_USD,
  INTERVIEW,
  INTERVIEW_USD,
  MOST_A_DAY_USD,
  PRICED_MODEL,
  PRICES,
  SCORING,
  TOOL_TOKENS,
} from './keyCosts.ts'

const tokens = (characters: number): number => characters / CHARACTERS_A_TOKEN
const dollars = (count: number, price: number): number => (count * price) / 1_000_000

// Each figure is worked out here a second time, one line of a bill at a time.
describe('what a key is billed, as the page shows it', () => {
  it('gives 100 ratings to the nearest dollar, the instructions kept through each run', () => {
    const kept =
      TOOL_TOKENS + tokens(SCORING.instructionCharacters + SCORING.profileCharacters)
    const runs = 100 / SCORING.postingsARun
    const bill =
      dollars(kept * runs, PRICES.cacheWrite) +
      dollars(kept * (100 - runs), PRICES.cacheRead) +
      dollars(tokens(SCORING.postingCharacters) * 100, PRICES.input) +
      dollars(SCORING.replyTokens * 100, PRICES.output)

    expect(HUNDRED_RATINGS_USD).toBe(Math.round(bill))
  })

  it('gives one interview to the nearest dollar, everything said so far sent each time', () => {
    const kept = TOOL_TOKENS + tokens(INTERVIEW.instructionCharacters)
    let bill = 0
    for (let call = 0; call < INTERVIEW.modelCalls; call += 1) {
      const saidSoFar =
        tokens(INTERVIEW.openingCharacters) +
        call * INTERVIEW.replyTokens +
        (call / INTERVIEW.modelCalls) * tokens(INTERVIEW.answerCharacters)
      // Someone who takes over five minutes to answer finds nothing kept.
      const price = call <= INTERVIEW.answers ? PRICES.cacheWrite : PRICES.cacheRead
      bill += dollars(kept, price)
      bill += dollars(saidSoFar, PRICES.input)
      bill += dollars(INTERVIEW.replyTokens, PRICES.output)
    }

    expect(INTERVIEW_USD).toBe(Math.round(bill))
  })

  it('gives the most for a day with nothing read back and everything at its longest', () => {
    const kept =
      TOOL_TOKENS + tokens(SCORING.instructionCharacters + SCORING.longestProfileCharacters)
    const bill =
      SCORING.postingsADay *
      (dollars(kept, PRICES.cacheWrite) +
        dollars(tokens(SCORING.postingCharacters), PRICES.input) +
        dollars(SCORING.longestReplyTokens, PRICES.output))

    expect(MOST_A_DAY_USD).toBeGreaterThanOrEqual(bill)
    expect(MOST_A_DAY_USD - bill).toBeLessThan(5)
    expect(MOST_A_DAY_USD % 5).toBe(0)
  })
})

// Read as the test runs, never imported: the container image type-checks this
// folder without the backend's beside it.
function backend(file: string): string {
  return readFileSync(`${import.meta.dirname}/../../../backend/src/job_board/${file}`, 'utf8')
}

describe("the page's copies of what the backend sends", () => {
  it.each([
    ['CHECK_MODEL', 'model_key/check.py', `"${PRICED_MODEL}"`],
    ['DAILY_LIMIT', 'scoring/daily_limit.py', String(SCORING.postingsADay)],
    ['BATCH_SIZE', 'scoring/batch.py', String(SCORING.postingsARun)],
    ['MAX_TOKENS', 'scoring/model.py', String(SCORING.longestReplyTokens)],
  ])('hold %s to its value in %s', (name, file, copy) => {
    expect(new RegExp(`^${name} = (\\S+)`, 'm').exec(backend(file))?.[1]).toBe(copy)
  })
})
