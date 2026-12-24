/**
 * What a person's key is likely to be billed, worked out from what this app
 * sends and from Anthropic's published prices. An estimate and never a promise:
 * nothing here is measured from a real bill, and each guess is named as one.
 *
 * When a price changes, change it in PRICES with the date it was read. When the
 * app sends more or less, change the part of it that did. The three figures
 * shown follow, and keyCosts.test.ts holds the parts copied from the backend to
 * the backend's own.
 */

/** Where the prices were read, and where a person checks them. */
export const PRICING_PAGE = 'https://platform.claude.com/docs/en/about-claude/pricing'

/** The date PRICES were read there, as the page shows it. */
export const PRICES_READ = 'December 24, 2026'

/** The model that rates postings and holds the interview. */
export const PRICED_MODEL = 'claude-opus-5-5'

/** US dollars for a million tokens. What the model thinks is billed as output. */
export const PRICES = {
  input: 4,
  // Keeping the opening of a request for five minutes, and reading it back.
  cacheWrite: 5,
  cacheRead: 0.2,
  output: 20,
}

/**
 * A guess, on the high side for English: Anthropic publishes no number of
 * characters to a token. Other languages can take more tokens than this.
 */
export const CHARACTERS_A_TOKEN = 3

// Anthropic adds this to a request that carries tools.
export const TOOL_TOKENS = 286

export const SCORING = {
  postingsADay: 100,
  postingsARun: 25,
  // The instructions and the form a rating is asked for in.
  instructionCharacters: 4_943,
  // A filled-in profile, and one with every section as long as it can be.
  profileCharacters: 1_600,
  longestProfileCharacters: 47_959,
  // Every posting is counted at the most of its text that is sent.
  postingCharacters: 7_983,
  // A guess: a rating's own words, and short thinking before them.
  replyTokens: 1_000,
  longestReplyTokens: 5_120,
}

export const INTERVIEW = {
  // The instructions and the tools that save each section.
  instructionCharacters: 13_077,
  // A dense two-page resume, with the profile as it stands.
  openingCharacters: 8_500,
  // Guesses: how often the person answers and how much they type, how often the
  // model is asked, and what it thinks and says each time.
  answers: 13,
  answerCharacters: 4_000,
  modelCalls: 30,
  replyTokens: 500,
}

function bill(tokens: Record<keyof typeof PRICES, number>): number {
  const millionths =
    tokens.input * PRICES.input +
    tokens.cacheWrite * PRICES.cacheWrite +
    tokens.cacheRead * PRICES.cacheRead +
    tokens.output * PRICES.output
  return millionths / 1_000_000
}

function tokensOf(characters: number): number {
  return characters / CHARACTERS_A_TOKEN
}

// The instructions are kept once for each run and read back for the rest of it.
function hundredRatings(): number {
  const kept = TOOL_TOKENS + tokensOf(SCORING.instructionCharacters + SCORING.profileCharacters)
  const runs = 100 / SCORING.postingsARun
  return bill({
    input: 100 * tokensOf(SCORING.postingCharacters),
    cacheWrite: runs * kept,
    cacheRead: (100 - runs) * kept,
    output: 100 * SCORING.replyTokens,
  })
}

// Each call sends all that was said before it, at the full price. The
// instructions are counted as kept again at the opening and after each answer,
// as for a person who takes longer than five minutes over every one.
function oneInterview(): number {
  const { answers, modelCalls, replyTokens } = INTERVIEW
  const kept = TOOL_TOKENS + tokensOf(INTERVIEW.instructionCharacters)
  // The replies, and the answers, that a call sends back, halfway through.
  const callsBefore = (modelCalls - 1) / 2
  const typedBefore = tokensOf(INTERVIEW.answerCharacters) * (callsBefore / modelCalls)
  const saidBefore =
    tokensOf(INTERVIEW.openingCharacters) + callsBefore * replyTokens + typedBefore
  return bill({
    input: modelCalls * saidBefore,
    cacheWrite: (1 + answers) * kept,
    cacheRead: (modelCalls - 1 - answers) * kept,
    output: modelCalls * replyTokens,
  })
}

// Everything at its longest, and nothing kept from one posting to the next.
function longestDay(): number {
  const kept =
    TOOL_TOKENS + tokensOf(SCORING.instructionCharacters + SCORING.longestProfileCharacters)
  return bill({
    input: SCORING.postingsADay * tokensOf(SCORING.postingCharacters),
    cacheWrite: SCORING.postingsADay * kept,
    cacheRead: 0,
    output: SCORING.postingsADay * SCORING.longestReplyTokens,
  })
}

/**
 * The figures shown, in whole US dollars: the first two to the nearest one, the
 * most a day could cost up to the next five, so that none of them looks exact.
 */
export const HUNDRED_RATINGS_USD = Math.round(hundredRatings())
export const INTERVIEW_USD = Math.round(oneInterview())
export const MOST_A_DAY_USD = Math.ceil(longestDay() / 5) * 5
