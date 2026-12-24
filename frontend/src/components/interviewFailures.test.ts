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

  it.each([ANTHROPIC, OPENAI, GOOGLE])(
    'does not lay a failure on $name for its key being the one saved now',
    (saved) => {
      for (const code of FAILURE_CODES) {
        // Only one sentence differs at all by whose key is saved: the next test's.
        if (code !== 'rate-limited') {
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
})
