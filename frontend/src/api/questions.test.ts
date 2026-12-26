import { afterEach, describe, expect, it, vi } from 'vitest'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import {
  lastQuestionWith,
  namedLeadWith,
  questionsAnswer,
  questionsWith,
  runningQuestion,
  stubQuestionService,
} from '../test/questionAnswers.ts'
import { askQuestion, fetchQuestions } from './questions.ts'

describe('the questions routes', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('reads the last question with the token, and gives it as the service does', async () => {
    const body = questionsWith({
      last: lastQuestionWith({
        about: namedLeadWith(),
        answer: [{ text: 'Start with ' }, { lead: namedLeadWith() }],
      }),
      left: 0,
      next_at: '2026-12-25T15:00:00Z',
    })
    const service = stubQuestionService({ read: [() => questionsAnswer(200, body)] })

    expect(await fetchQuestions(signedIn)).toEqual({ questions: body })
    const [, init] = service.reads()[0]!
    expect(new Headers(init?.headers).get('Authorization')).toBe(`Bearer ${TOKEN}`)
  })

  it.each([
    ['a failure this page does not know', { ...lastQuestionWith({ answer: null }), failure: 'toString' }],
    ['a part that is neither words nor a lead', { ...lastQuestionWith(), answer: [{ html: '<b>' }] }],
    ['a lead with no address', { ...lastQuestionWith(), answer: [{ lead: { ...namedLeadWith(), url: null } }] }],
    ['a question with no words', { ...lastQuestionWith(), question: null }],
  ])('says that the page is too old for %s', async (_what, last) => {
    const body = { ...questionsWith(), last } as ReturnType<typeof questionsWith>
    stubQuestionService({ read: [() => questionsAnswer(200, body)] })

    expect(await fetchQuestions(signedIn)).toBe('page-too-old')
  })

  it('asks a question about a job in the body, and gives it as running', async () => {
    const body = questionsWith({ last: runningQuestion(), left: 19 })
    const service = stubQuestionService({ ask: [() => questionsAnswer(202, body)] })

    expect(await askQuestion(signedIn, 'What does it pay?', 7)).toEqual({
      questions: body,
    })
    expect(service.asked()).toEqual([{ question: 'What does it pay?', about: 7 }])
  })

  it.each([
    [404, 'no such lead', 'This job is no longer among your leads. Take it off to ask without it.'],
    [409, 'Your last question is still being answered; wait for it to finish.', 'Your last question is still being answered; wait for it to finish.'],
    [
      422,
      [{ type: 'question_too_long', loc: ['body', 'question'], msg: 'A question can be at most 500 characters' }],
      'A question can be at most 500 characters.',
    ],
    [429, 'You can ask the next in 5 minutes.', 'You can ask the next in 5 minutes.'],
  ])('says why a question was refused with a %i', async (status, detail, message) => {
    stubQuestionService({ ask: [() => questionsAnswer(status, { detail })] })

    expect(await askQuestion(signedIn, 'Which first?', null)).toEqual({ refused: message })
  })

  it('takes any other answer, and a request that failed, as none', async () => {
    stubQuestionService({
      ask: [
        () => questionsAnswer(500, { detail: 'Internal Server Error' }),
        () => questionsAnswer(404, { detail: 'Not Found' }),
        () => Promise.reject(new TypeError('Failed to fetch')),
      ],
    })

    for (let time = 0; time < 3; time += 1) {
      expect(await askQuestion(signedIn, 'Which first?', null)).toBe('unknown')
    }
  })
})
