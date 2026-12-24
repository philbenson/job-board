import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import {
  CHARACTERS_A_TOKEN,
  EXAMPLE_LIMIT_DAYS,
  EXAMPLE_LIMIT_USD,
  FULL_LENGTH_DAY_USD,
  HUNDRED_RATINGS_USD,
  INTERVIEW,
  INTERVIEW_USD,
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
    // A rating is asked for with no tools, so nothing is added for them.
    const kept = tokens(SCORING.instructionCharacters + SCORING.profileCharacters)
    const runs = 100 / SCORING.postingsARun
    const bill =
      dollars(kept * runs, PRICES.cacheWrite) +
      dollars(kept * (100 - runs), PRICES.cacheRead) +
      dollars(tokens(SCORING.postingCharacters) * 100, PRICES.input) +
      dollars(SCORING.replyTokens * 100, PRICES.output)

    expect(HUNDRED_RATINGS_USD).toBe(Math.round(bill))
    expect(EXAMPLE_LIMIT_DAYS).toBe(Math.floor(EXAMPLE_LIMIT_USD / bill))
  })

  it('gives one interview to the nearest dollar, everything said so far sent each time', () => {
    // The resume is kept with the instructions.
    const kept =
      TOOL_TOKENS + tokens(INTERVIEW.instructionCharacters + INTERVIEW.resumeCharacters)
    let bill = 0
    for (let call = 0; call < INTERVIEW.modelCalls; call += 1) {
      const saidSoFar =
        tokens(INTERVIEW.profileCharacters) +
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

  it('gives a day up to the next five dollars, nothing read back and everything at its longest', () => {
    const kept = tokens(SCORING.instructionCharacters + SCORING.longestProfileCharacters)
    const bill =
      SCORING.postingsADay *
      (dollars(kept, PRICES.cacheWrite) +
        dollars(tokens(SCORING.postingCharacters), PRICES.input) +
        dollars(SCORING.longestReplyTokens, PRICES.output))

    expect(FULL_LENGTH_DAY_USD).toBe(Math.ceil(bill / 5) * 5)
  })
})

// Read as the test runs, never imported: the container image type-checks this
// folder without the backend's beside it.
function backend(file: string): string {
  return readFileSync(`${import.meta.dirname}/../../../backend/src/job_board/${file}`, 'utf8')
}

describe("the page's copies of what the backend sends", () => {
  it.each([
    // The page names the model as a person reads it, the backend by its id.
    ['CHECK_MODEL', 'model_key/check.py', `"${PRICED_MODEL.toLowerCase().replace(/[ .]/g, '-')}"`],
    ['DAILY_LIMIT', 'scoring/daily_limit.py', String(SCORING.postingsADay)],
    ['BATCH_SIZE', 'scoring/batch.py', String(SCORING.postingsARun)],
    ['MAX_TOKENS', 'scoring/model.py', String(SCORING.longestReplyTokens)],
  ])('hold %s to its value in %s', (name, file, copy) => {
    expect(new RegExp(`^${name} = (\\S+)`, 'm').exec(backend(file))?.[1]).toBe(copy)
  })
})
