import { type Check, fieldsOf, isDate, isText, orNull, passes, wholeFrom } from './checks.ts'
import { isFailureCode } from './interview.ts'
import { isNoSuchLead } from './leadRefused.ts'
import { refusalIn } from './refusals.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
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

type Got = { questions: QuestionsBody }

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
  // reload brings the newer, so the whole body reads as "page-too-old".
  failure: orNull(isFailureCode),
}

const QUESTIONS_FIELDS: Record<keyof QuestionsBody, Check> = {
  last: orNull((value) => passes(value, LAST_FIELDS)),
  left: isCount,
  a_day: isCount,
  next_at: orNull(isDate),
}

/** Reads the signed-in person's last question. */
export function fetchQuestions(
  getToken: GetToken,
  signal?: AbortSignal,
): Promise<Outcome<Got>> {
  return request({
    getToken,
    path: '/questions/latest',
    signal,
    read: (status, body) => (status === 200 ? gotFrom(body) : null),
  })
}

/**
 * Asks `question`, about the posting `about` or none. It comes back as it runs:
 * the route starts a task and does not wait for the model.
 */
export function askQuestion(
  getToken: GetToken,
  question: string,
  about: number | null,
  signal?: AbortSignal,
): Promise<Outcome<Got | Refused>> {
  return request<Got | Refused>({
    getToken,
    path: '/questions',
    method: 'POST',
    json: { question, about } satisfies QuestionToAsk,
    signal,
    read: (status, body) => {
      if (status === 202) {
        return gotFrom(body)
      }
      return isNoSuchLead(status, body) ? { refused: NOT_A_LEAD } : refusalIn(status, body)
    },
  })
}

function gotFrom(body: unknown): Got | null {
  return isQuestions(body) ? { questions: body } : null
}

function isQuestions(body: unknown): body is QuestionsBody {
  return passes(body, QUESTIONS_FIELDS)
}

function isPart(value: unknown): boolean {
  const part = fieldsOf<{ text: string; lead: NamedLead }>(value)
  return part !== null && (isText(part.text) || passes(part.lead, LEAD_FIELDS))
}
