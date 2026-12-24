import { vi } from 'vitest'
import type { LastQuestion, NamedLead, QuestionsBody } from '../api/questions.ts'

/** Nothing asked yet, with any field replaced. */
export function questionsWith(fields: Partial<QuestionsBody> = {}): QuestionsBody {
  return { last: null, left: 20, a_day: 20, next_at: null, ...fields }
}

/** A question answered in one sentence, with any field replaced. */
export function lastQuestionWith(fields: Partial<LastQuestion> = {}): LastQuestion {
  return {
    question: 'Which should I apply to first?',
    about: null,
    asked_at: '2026-12-24T15:00:00.123456Z',
    running: false,
    answer: [{ text: 'The one with the most in common with your profile.' }],
    failure: null,
    ...fields,
  }
}

/** A question whose run goes on. */
export function runningQuestion(fields: Partial<LastQuestion> = {}): LastQuestion {
  return lastQuestionWith({ running: true, answer: null, ...fields })
}

/** A lead as an answer names it, with any field replaced. */
export function namedLeadWith(fields: Partial<NamedLead> = {}): NamedLead {
  return {
    posting_id: 7,
    title: 'Harbour Engineer',
    company: 'Ottermere Example',
    url: 'https://boards.example.com/jobs/7',
    source: 'greenhouse',
    ...fields,
  }
}

/** What the routes refuse with: a sentence, or the rules a question broke. */
type RefusalBody = { detail: string | { msg: string }[] }

export function questionsAnswer(
  status: number,
  body: QuestionsBody | RefusalBody,
): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    }),
  )
}

type Reply = () => Promise<Response>

/** A request that never answers. */
export const never: Reply = () => new Promise<Response>(() => {})

/**
 * Stands in for the two routes. Each request to one takes its next reply, the
 * last of them again once there is no other, and a route with none never answers.
 */
export function stubQuestionService({ read = [], ask = [] }: { read?: Reply[]; ask?: Reply[] }) {
  const replies = { read: [...read], ask: [...ask] }
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    const method = init?.method ?? 'GET'
    const route =
      url === '/api/questions' && method === 'POST'
        ? 'ask'
        : url === '/api/questions/latest' && method === 'GET'
          ? 'read'
          : null
    if (route === null) {
      return Promise.reject(new TypeError(`unexpected request to ${url}`))
    }
    const left = replies[route]
    return ((left.length > 1 ? left.shift() : left[0]) ?? never)()
  })
  vi.stubGlobal('fetch', fetchMock)
  return {
    reads: () => fetchMock.mock.calls.filter(([, init]) => init?.method !== 'POST'),
    /** What was asked, as the bodies sent. */
    asked: (): unknown[] =>
      fetchMock.mock.calls
        .filter(([, init]) => init?.method === 'POST')
        .map(([, init]) => JSON.parse(init?.body as string) as unknown),
  }
}
