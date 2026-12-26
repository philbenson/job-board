import { afterEach, describe, expect, it, vi } from 'vitest'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import {
  answerInterview,
  deleteInterview,
  fetchInterview,
  retryInterview,
  startInterview,
  type AnswerBody,
  type AnswerRefusalBody,
  type ConflictBody,
  type InterviewBody,
} from './interview.ts'

const STEP = '1f0a-first-question'

const WAITING = {
  status: 'waiting',
  missing: [],
  failure: null,
  question: 'Which titles are you after?',
  step: STEP,
  entries: [
    { kind: 'notice', text: 'The interviewer has read your resume.' },
    { kind: 'saved', section: 'skills' },
    { kind: 'interviewer', text: 'Which titles are you after?' },
  ],
  model_calls: 3,
  model_call_limit: 60,
} satisfies InterviewBody
const RUNNING = { ...WAITING, status: 'running', question: null, step: null } satisfies InterviewBody
const NOT_WAITING = { detail: 'The interview is not waiting on an answer.' } satisfies ConflictBody
const NO_INTERVIEW = { detail: 'No interview started.' } satisfies ConflictBody
const BLANK = {
  detail: [{ type: 'answer_blank', loc: ['body', 'text'], msg: 'An answer cannot be blank' }],
} satisfies AnswerRefusalBody

// A body the contract allows, typed so it changes when the backend's does.
function answer(status: number, body: InterviewBody | ConflictBody | AnswerRefusalBody): Promise<Response> {
  return Promise.resolve(answerText(status, JSON.stringify(body)))
}

// A body outside the contract, written out on purpose.
function answerText(status: number, text: string): Response {
  return new Response(text, { status, headers: { 'Content-Type': 'application/json' } })
}

function stubFetch(reply: (url: string, init?: RequestInit) => Promise<Response>) {
  const fetchMock = vi.fn(reply)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('fetchInterview', () => {
  it('reads the interview from a 200 with the bearer token', async () => {
    const fetchMock = stubFetch(() => answer(200, WAITING))

    await expect(fetchInterview(signedIn)).resolves.toEqual({ interview: WAITING })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/interview')
    expect(init?.method).toBe('GET')
    expect(new Headers(init?.headers).get('Authorization')).toBe(`Bearer ${TOKEN}`)
  })

  it.each([
    ['a status it does not know', { ...WAITING, status: 'paused' }],
    ['a failure code it does not know', { ...WAITING, failure: 'lost-claim' }],
    ['no failure code, not even null', { ...WAITING, failure: undefined }],
    ['a missing item it does not know', { ...WAITING, missing: ['payment'] }],
    ['a missing item named after a property every object inherits', { ...WAITING, missing: ['constructor'] }],
    ['a question that is not text', { ...WAITING, question: 7 }],
    ['no question, not even null', { ...WAITING, question: undefined }],
    ['a step that is not text', { ...WAITING, step: 7 }],
    ['no step, not even null', { ...WAITING, step: undefined }],
    ['an entry of a kind it does not know', { ...WAITING, entries: [{ kind: 'aside', text: 'Hi' }] }],
    ['a line without its text', { ...WAITING, entries: [{ kind: 'interviewer' }] }],
    ['a saved section it does not know', { ...WAITING, entries: [{ kind: 'saved', section: 'hobbies' }] }],
    ['a count that is not a whole number', { ...WAITING, model_calls: 2.5 }],
    ['no limit', { ...WAITING, model_call_limit: undefined }],
  ])('says that the page is too old for a body with %s', async (_shape, body) => {
    stubFetch(() => Promise.resolve(answerText(200, JSON.stringify(body))))

    await expect(fetchInterview(signedIn)).resolves.toBe('page-too-old')
  })
})

describe('startInterview', () => {
  it('posts the start and reads the running interview from a 202', async () => {
    const fetchMock = stubFetch(() => answer(202, { ...RUNNING, entries: [] }))

    await expect(startInterview(signedIn)).resolves.toEqual({
      interview: { ...RUNNING, entries: [] },
    })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/interview')
    expect(init?.method).toBe('POST')
  })

  it("reports a 409's sentence", async () => {
    stubFetch(() => answer(409, { detail: 'Your interview has already started.' }))

    await expect(startInterview(signedIn)).resolves.toEqual({
      conflict: 'Your interview has already started.',
    })
  })

  it('has no answer for a 409 without a sentence, and for a 200', async () => {
    stubFetch(() => Promise.resolve(answerText(409, '{"detail": ""}')))
    await expect(startInterview(signedIn)).resolves.toBe('unknown')

    stubFetch(() => answer(200, RUNNING))
    await expect(startInterview(signedIn)).resolves.toBe('unknown')
  })
})

describe('answerInterview', () => {
  it('posts the answer as typed, line breaks and all, with the step of its question, and reads the 202', async () => {
    const fetchMock = stubFetch(() => answer(202, RUNNING))
    const text = 'Staff engineer\n\tor principal'

    await expect(answerInterview(signedIn, text, STEP)).resolves.toEqual({ interview: RUNNING })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/interview/answer')
    expect(init?.method).toBe('POST')
    expect(new Headers(init?.headers).get('Content-Type')).toBe('application/json')
    expect(JSON.parse(init?.body as string)).toEqual({ text, step: STEP } satisfies AnswerBody)
  })

  it("reports a 404 as no interview, a 409's sentence and a 422's first rule", async () => {
    stubFetch(() => answer(404, NO_INTERVIEW))
    await expect(answerInterview(signedIn, 'Hi', STEP)).resolves.toBe('no interview')

    stubFetch(() => answer(409, NOT_WAITING))
    await expect(answerInterview(signedIn, 'Hi', STEP)).resolves.toEqual({
      conflict: NOT_WAITING.detail,
    })

    stubFetch(() => answer(422, BLANK))
    await expect(answerInterview(signedIn, ' ', STEP)).resolves.toEqual({
      refused: 'An answer cannot be blank.',
    })
  })

  it('has no answer for a 422 naming no rule', async () => {
    stubFetch(() => Promise.resolve(answerText(422, '{"detail": []}')))

    await expect(answerInterview(signedIn, 'Hi', STEP)).resolves.toBe('unknown')
  })
})

describe('retryInterview', () => {
  it('posts the retry and reads the 202, a 404 and a 409', async () => {
    const fetchMock = stubFetch(() => answer(202, RUNNING))
    await expect(retryInterview(signedIn)).resolves.toEqual({ interview: RUNNING })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/interview/retry')
    expect(init?.method).toBe('POST')

    stubFetch(() => answer(404, NO_INTERVIEW))
    await expect(retryInterview(signedIn)).resolves.toBe('no interview')

    const notFailed = { detail: 'The interview has not failed, so there is nothing to retry.' }
    stubFetch(() => answer(409, notFailed))
    await expect(retryInterview(signedIn)).resolves.toEqual({ conflict: notFailed.detail })
  })
})

describe('a well-shaped body under a status the contract does not give it', () => {
  it.each([
    ['a read', 202, 'not-sent', () => fetchInterview(signedIn)],
    ['a read', 500, 'not-sent', () => fetchInterview(signedIn)],
    ['an answer', 200, 'unknown', () => answerInterview(signedIn, 'Hi', STEP)],
    ['an answer', 500, 'unknown', () => answerInterview(signedIn, 'Hi', STEP)],
    ['a retry', 200, 'unknown', () => retryInterview(signedIn)],
    ['a retry', 500, 'unknown', () => retryInterview(signedIn)],
  ])('is no answer to %s that answers %i', async (_request, status, outcome, send) => {
    stubFetch(() => answer(status, RUNNING))

    await expect(send()).resolves.toBe(outcome)
  })
})

describe('deleteInterview', () => {
  it('sends the delete and reads a 204, a 404 and a 409', async () => {
    const fetchMock = stubFetch(() => Promise.resolve(new Response(null, { status: 204 })))
    await expect(deleteInterview(signedIn)).resolves.toBe('deleted')
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/interview')
    expect(init?.method).toBe('DELETE')

    stubFetch(() => answer(404, NO_INTERVIEW))
    await expect(deleteInterview(signedIn)).resolves.toBe('no interview')

    const running = { detail: 'The interview is taking its turn; wait for it to finish.' }
    stubFetch(() => answer(409, running))
    await expect(deleteInterview(signedIn)).resolves.toEqual({ conflict: running.detail })
  })

  it('has no answer for a 200', async () => {
    stubFetch(() => answer(200, WAITING))

    await expect(deleteInterview(signedIn)).resolves.toBe('unknown')
  })
})
