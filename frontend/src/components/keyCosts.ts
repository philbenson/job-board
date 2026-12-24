/**
 * What a person's key is likely to be billed, worked out from what this app
 * sends and from Anthropic's published prices. An estimate and never a promise:
 * nothing here is measured from a real bill, and each guess is named as one. In
 * none of the figures: a discount or a tax on the person's account, and the tenth
 * more that Anthropic asks of a workspace that keeps its requests in the United
 * States.
 *
 * When a price changes, change it in PRICES with the date it was read. When the
 * app sends more or less, change the part of it that did. The figures shown
 * follow.
 *
 * Held to the backend's own by keyCosts.test.ts: the model, the postings in a
 * day, the postings in a run, the longest reply to a rating, the questions in a
 * day and all that one may take, and the prices with their address and date,
 * which the backend works out what was spent from.
 * Nothing holds the counts of characters: they were measured by hand on December
 * 24, 2026, so a longer prompt or a wider limit on a profile leaves them behind.
 */

/** Where the prices were read, and where a person checks them. */
export const PRICING_PAGE = 'https://platform.claude.com/docs/en/about-claude/pricing'

/** The date PRICES were read there, as the page shows it. */
export const PRICES_READ = 'December 24, 2026'

/** The model that rates, interviews and answers questions, by the name the page shows. */
export const PRICED_MODEL = 'Claude Opus 5.5'

/** US dollars for a million tokens. What the model thinks is billed as output. */
export const PRICES = {
  input: 4,
  // Keeping the opening of a request for five minutes, and reading it back.
  cacheWrite: 5,
  cacheRead: 0.2,
  output: 20,
}

/**
 * For English, from Anthropic's glossary: about 3.5 characters on models before
 * 4.7, and about 30 percent more tokens for the same text since. Other languages
 * can take many more tokens than this.
 */
export const CHARACTERS_A_TOKEN = 2.7

// Anthropic adds this to a request that carries tools: the interview's and a
// question's do, and a rating's do not.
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
  // A dense two-page resume, kept with the instructions.
  resumeCharacters: 7_500,
  // The profile as it stands, said at the opening.
  profileCharacters: 1_000,
  // Guesses: how often the person answers and how much they type, how often the
  // model is asked, and what it thinks and says each time.
  answers: 13,
  answerCharacters: 4_000,
  modelCalls: 30,
  replyTokens: 500,
}

export const QUESTIONS = {
  aDay: 20,
  // The instructions and the tools that look at the leads.
  instructionCharacters: 6_401,
  // Guesses: a full list of leads, and short replies.
  usual: { requests: 3, readCharacters: 12_000, replyTokens: 400 },
  // All that one may take.
  longest: { requests: 6, readCharacters: 60_000, replyTokens: 3_000 },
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
  const kept = tokensOf(SCORING.instructionCharacters + SCORING.profileCharacters)
  const runs = 100 / SCORING.postingsARun
  return bill({
    input: 100 * tokensOf(SCORING.postingCharacters),
    cacheWrite: runs * kept,
    cacheRead: (100 - runs) * kept,
    output: 100 * SCORING.replyTokens,
  })
}

// Each call sends all that was said before it, at the full price. The
// instructions and the resume are counted as kept again at the opening and after each answer,
// as for a person who takes longer than five minutes over every one.
function oneInterview(): number {
  const { answers, modelCalls, replyTokens } = INTERVIEW
  const kept =
    TOOL_TOKENS + tokensOf(INTERVIEW.instructionCharacters + INTERVIEW.resumeCharacters)
  // The replies, and the answers, that a call sends back, halfway through.
  const callsBefore = (modelCalls - 1) / 2
  const typedBefore = tokensOf(INTERVIEW.answerCharacters) * (callsBefore / modelCalls)
  const saidBefore =
    tokensOf(INTERVIEW.profileCharacters) + callsBefore * replyTokens + typedBefore
  return bill({
    input: modelCalls * saidBefore,
    cacheWrite: (1 + answers) * kept,
    cacheRead: (modelCalls - 1 - answers) * kept,
    output: modelCalls * replyTokens,
  })
}

// All that is read is counted as read at once, after the first request. Each later
// one sends it again, and the replies before it, at the full price.
function oneQuestion({ requests, readCharacters, replyTokens }: typeof QUESTIONS.usual): number {
  const kept = TOOL_TOKENS + tokensOf(QUESTIONS.instructionCharacters)
  const later = requests - 1
  return bill({
    input: later * (tokensOf(readCharacters) + (requests / 2) * replyTokens),
    cacheWrite: kept,
    cacheRead: later * kept,
    output: requests * replyTokens,
  })
}

// English at its longest everywhere, and nothing kept from one posting to the
// next. A day can still cost more: a request that got no answer is outside the
// 100 and may be billed, and other languages take more tokens.
function fullLengthDay(): number {
  const kept = tokensOf(SCORING.instructionCharacters + SCORING.longestProfileCharacters)
  return bill({
    input: SCORING.postingsADay * tokensOf(SCORING.postingCharacters),
    cacheWrite: SCORING.postingsADay * kept,
    cacheRead: 0,
    output: SCORING.postingsADay * SCORING.longestReplyTokens,
  })
}

/**
 * The figures shown, in whole US dollars to the nearest one, but for most
 * questions, which are in cents up to the next five, and a day with everything at
 * its longest, up to the next five dollars, so that none of them looks exact.
 * None is a ceiling: only a limit set at Anthropic is one.
 */
export const HUNDRED_RATINGS_USD = Math.round(hundredRatings())
export const INTERVIEW_USD = Math.round(oneInterview())
export const QUESTION_CENTS = Math.ceil(oneQuestion(QUESTIONS.usual) * 20) * 5
export const LONGEST_QUESTION_USD = Math.round(oneQuestion(QUESTIONS.longest))
export const FULL_LENGTH_DAY_USD = Math.ceil(fullLengthDay() / 5) * 5

/** A monthly limit to start with, and the days of 100 ratings it pays for. */
export const EXAMPLE_LIMIT_USD = 10
export const EXAMPLE_LIMIT_DAYS = Math.floor(EXAMPLE_LIMIT_USD / hundredRatings())
