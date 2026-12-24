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
  LONGEST_QUESTION_USD,
  PRICED_MODEL,
  PRICES,
  PRICES_READ,
  PRICING_PAGE,
  QUESTION_CENTS,
  QUESTIONS,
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

  it('gives a question up to the next five cents, and the longest to the nearest dollar', () => {
    const bill = ({ requests, readCharacters, replyTokens }: typeof QUESTIONS.usual): number => {
      const kept = TOOL_TOKENS + tokens(QUESTIONS.instructionCharacters)
      let sum = 0
      for (let before = 0; before < requests; before += 1) {
        // All that is read is read after the first request.
        const read = before === 0 ? 0 : tokens(readCharacters)
        sum += dollars(kept, before === 0 ? PRICES.cacheWrite : PRICES.cacheRead)
        sum += dollars(read + before * replyTokens, PRICES.input)
        sum += dollars(replyTokens, PRICES.output)
      }
      return sum
    }

    expect(QUESTION_CENTS).toBe(Math.ceil((bill(QUESTIONS.usual) * 100) / 5) * 5)
    expect(LONGEST_QUESTION_USD).toBe(Math.round(bill(QUESTIONS.longest)))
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

// The page names the model as a person reads it, the backend by its id.
const PRICED_MODEL_ID = PRICED_MODEL.toLowerCase().replace(/[ .]/g, '-')

describe("the page's copies of what the backend sends", () => {
  it.each([
    ['MODEL', 'providers/anthropic.py', `"${PRICED_MODEL_ID}"`],
    ['DAILY_LIMIT', 'scoring/daily_limit.py', String(SCORING.postingsADay)],
    ['BATCH_SIZE', 'scoring/batch.py', String(SCORING.postingsARun)],
    ['MAX_TOKENS', 'scoring/model.py', String(SCORING.longestReplyTokens)],
    ['QUESTIONS_A_DAY', 'questions/limits.py', String(QUESTIONS.aDay)],
    ['MODEL_CALLS', 'questions/limits.py', String(QUESTIONS.longest.requests)],
    ['MAX_TEXT_READ', 'questions/limits.py', String(QUESTIONS.longest.readCharacters)],
    ['MAX_TOKENS', 'questions/model.py', String(QUESTIONS.longest.replyTokens)],
  ])('hold %s to its value in %s', (name, file, copy) => {
    const value = new RegExp(`^${name} = (\\S+)`, 'm').exec(backend(file))?.[1]
    expect(value?.replaceAll('_', '')).toBe(copy)
  })
})

// The backend prices what a key was used for, this page what it is likely to be.
describe("the page's copy of the prices the backend works out a cost from", () => {
  const prices = backend('providers/anthropic.py')

  it('has the same four for the model it names', () => {
    const ofModel = prices.split(`"${PRICED_MODEL_ID}": Price(`)[1]?.split('\n    )')[0] ?? ''
    const price = (kind: string): number =>
      Number(new RegExp(`\\b${kind}=Decimal\\("([\\d.]+)"\\)`).exec(ofModel)?.[1])

    expect({
      input: price('input'),
      cacheWrite: price('cache_write'),
      cacheRead: price('cache_read'),
      output: price('output'),
    }).toEqual(PRICES)
  })

  it('was read on the same day, at the same address', () => {
    const [year, month, day] =
      /^PRICES_READ_ON = date\((.+)\)/m.exec(prices)?.[1]?.split(', ').map(Number) ?? []
    const read = new Date(Number(year), Number(month) - 1, Number(day))

    expect(read.toLocaleDateString('en-US', { dateStyle: 'long' })).toBe(PRICES_READ)
    expect(prices).toContain(new URL(PRICING_PAGE).pathname)
  })
})
