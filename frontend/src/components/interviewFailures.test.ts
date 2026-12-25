import { describe, expect, it } from 'vitest'
import { FAILURE_CODES } from '../api/interview.ts'
import { ANTHROPIC, GOOGLE, OPENAI } from '../test/providerAnswers.ts'
import { failureSentence } from './interviewFailures.ts'

describe('failureSentence', () => {
  it('says a sentence of its own for every failure code the backend sends', () => {
    const sentences = FAILURE_CODES.map((code) => failureSentence(code, ANTHROPIC))

    expect(FAILURE_CODES).toHaveLength(19)
    for (const sentence of sentences) {
      expect(sentence).toMatch(/^[A-Z].*\.$/)
      // A question about the leads fails with the same sentences.
      expect(sentence).not.toMatch(/interview/i)
    }
    expect(new Set(sentences).size).toBe(sentences.length)
  })

  it('does not say of an interrupted run that no reply came, since one may have', () => {
    expect(failureSentence('interrupted', null)).toBe(
      'The service stopped before this was finished.',
    )
  })

  it('says of a model that was not found whose doing it may be, and when it is not the key’s', () => {
    expect(failureSentence('model-not-found', null)).toBe(
      'The model’s provider did not find the model this needs. Either the key this ran on may not use it, or it is no longer offered. If a second key fails in the same way, it is the service that must change: tell whoever runs it.',
    )
  })

  it.each([ANTHROPIC, OPENAI, GOOGLE])(
    'does not lay a failure on $name for its key being the one saved now',
    (saved) => {
      for (const code of FAILURE_CODES) {
        // Only these two differ at all by whose key is saved: the next tests'.
        if (code !== 'rate-limited' && code !== 'not-permitted') {
          expect(failureSentence(code, saved)).toBe(failureSentence(code, null))
        }
        expect(failureSentence(code, null)).not.toMatch(/Anthropic|OpenAI|Google/)
      }
    },
  )

  it('tells the holder of a Google key what else may limit it, and nobody else', () => {
    const limited = 'The model’s provider is limiting requests on the key this ran on. Wait a minute.'

    expect(failureSentence('rate-limited', null)).toBe(limited)
    expect(failureSentence('rate-limited', ANTHROPIC)).toBe(limited)
    expect(failureSentence('rate-limited', OPENAI)).toBe(limited)
    expect(failureSentence('rate-limited', GOOGLE)).toBe(
      `${limited} If that was a Google key and it goes on, check that its project has billing set up: Google may refuse one that has none in the same way.`,
    )
  })

  it('sends the holder of a Google key to its Billing page before another key, and nobody else', () => {
    const refused =
      'The key this ran on is not allowed to use the model this needs. If it is still your key, save another above, or save it again to see which model that is.'

    expect(failureSentence('not-permitted', null)).toBe(refused)
    expect(failureSentence('not-permitted', ANTHROPIC)).toBe(refused)
    expect(failureSentence('not-permitted', OPENAI)).toBe(refused)
    expect(failureSentence('not-permitted', GOOGLE)).toBe(
      'The key this ran on is not allowed to use the model this needs. If it is still your key, the cause may be the key itself, or the billing of its project: none set up, or an unpaid balance. If Google’s Billing page shows either, put it right there and save the same key again: a new key of that project would be refused too. If it shows neither, save another above.',
    )
  })
})
