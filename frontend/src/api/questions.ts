import { askWithin } from './askWithin.ts'
import { type Check, fieldsOf, isDate, isText, orNull, passes, wholeFrom } from './checks.ts'
import { isFailureCode } from './interview.ts'
import { isNoSuchLead } from './leadRefused.ts'
import { refusedSentence } from './refusedSentence.ts'
import type { paths } from './schema.ts'

/** The signed-in person's last question, and how many more they may ask. */
export type QuestionsBody =
  paths['/questions/latest']['get']['responses'][200]['content']['application/json']

/** A question as it stands: running, answered, or failed. */
export type LastQuestion = NonNullable<QuestionsBody['last']>

/** A stretch of an answer: words the model wrote, or a lead it named. */
export type AnswerPart = NonNullable<LastQuestion['answer']>[number]

/** What an answer shows of a lead it names. */
export type NamedLead = Extract<AnswerPart, { lead: unknown }>['lead']

type QuestionToAsk = paths['/questions']['post']['requestBody']['content']['application/json']

type Got = { kind: 'questions'; questions: QuestionsBody }

/** The service took no question, with the sentence to show for it. */
type Refused = { kind: 'refused'; message: string }

type Failure = 'unavailable' | 'aborted'

export type QuestionsRead = Got | Failure
export type QuestionAsked = Got | Refused | Failure

// Each route reads or writes a few rows and starts at most a task, never
// waiting on the model, so a reply slower than this is no reply at all.
export const QUESTIONS_TIMEOUT_MS = 5_000

const NOT_A_LEAD = 'This job is no longer among your leads. Take it off to ask without it.'

const isCount = wholeFrom(0, Number.MAX_SAFE_INTEGER)

const LEAD_FIELDS: Record<keyof NamedLead, Check> = {
  posting_id: Number.isInteger,
  title: isText,
  company: isText,
  url: isText,
  source: isText,
}

const LAST_FIELDS: Record<keyof LastQuestion, Check> = {
  question: isText,
  about: orNull((value) => passes(value, LEAD_FIELDS)),
  asked_at: isDate,
  running: (value) => typeof value === 'boolean',
  answer: orNull((value) => Array.isArray(value) && value.every(isPart)),
  // One this page does not know means it is older than the service, and only a
  // reload brings the newer, so the whole body reads as no answer.
  failure: orNull(isFailureCode),
}

const QUESTIONS_FIELDS: Record<keyof QuestionsBody, Check> = {
  last: orNull((value) => passes(value, LAST_FIELDS)),
  left: isCount,
  a_day: isCount,
  next_at: orNull(isDate),
}

/**
 * Reads the signed-in person's last question. Resolves to it only for a 200 of
 * the contract's shape; to "unavailable" for any other answer, a failed request
 * or no answer within QUESTIONS_TIMEOUT_MS; and to "aborted" for the caller's
 * abort. Never rejects.
 */
export function fetchQuestions(token: string, signal?: AbortSignal): Promise<QuestionsRead> {
  return askWithin(QUESTIONS_TIMEOUT_MS, signal, async (requestSignal) => {
    const response = await fetch('/api/questions/latest', {
      headers: { Authorization: `Bearer ${token}` },
      signal: requestSignal,
    })
    return response.status === 200 ? gotFrom(await response.json()) : 'unavailable'
  })
}

/**
 * Asks `question`, about the posting `about` or none. Resolves to the question
 * as it runs for a 202; to the sentence to show for one the service refused; and
 * like fetchQuestions otherwise. Never rejects.
 */
export function askQuestion(
  token: string,
  question: string,
  about: number | null,
  signal?: AbortSignal,
): Promise<QuestionAsked> {
  const toAsk: QuestionToAsk = { question, about }
  return askWithin(QUESTIONS_TIMEOUT_MS, signal, async (requestSignal) => {
    const response = await fetch('/api/questions', {
      method: 'POST',
      headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
      body: JSON.stringify(toAsk),
      signal: requestSignal,
    })
    const body: unknown = await response.json()
    if (response.status === 202) {
      return gotFrom(body)
    }
    const message = isNoSuchLead(response.status, body)
      ? NOT_A_LEAD
      : refusedSentence(response.status, body)
    return message === null ? 'unavailable' : { kind: 'refused', message }
  })
}

function gotFrom(body: unknown): Got | 'unavailable' {
  return isQuestions(body) ? { kind: 'questions', questions: body } : 'unavailable'
}

function isQuestions(body: unknown): body is QuestionsBody {
  return passes(body, QUESTIONS_FIELDS)
}

function isPart(value: unknown): boolean {
  const part = fieldsOf<{ text: string; lead: NamedLead }>(value)
  return part !== null && (isText(part.text) || passes(part.lead, LEAD_FIELDS))
}
