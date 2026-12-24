import { describe, expect, it } from 'vitest'
import { FAILURE_CODES } from '../api/interview.ts'
import { ANTHROPIC, GOOGLE, OPENAI } from '../test/providerAnswers.ts'
import { failureSentence } from './interviewFailures.ts'

describe('failureSentence', () => {
  it.each([
    ['Anthropic', ANTHROPIC],
    ['OpenAI', OPENAI],
    ['Google', GOOGLE],
    ['no known provider', null],
  ])('says a sentence of its own for every failure code the backend sends, with a key of %s', (_name, provider) => {
    const sentences = FAILURE_CODES.map((code) => failureSentence(code, provider))
    const others = [ANTHROPIC, OPENAI, GOOGLE].filter((one) => one !== provider)

    expect(FAILURE_CODES).toHaveLength(19)
    for (const sentence of sentences) {
      expect(sentence).toMatch(/^[A-Z].*\.$/)
      // A question about the leads fails with the same sentences.
      expect(sentence).not.toMatch(/interview/i)
      for (const other of others) {
        expect(sentence).not.toContain(other.name)
      }
    }
    expect(new Set(sentences).size).toBe(sentences.length)
  })

  it('names the provider of the saved key, and says “the model’s provider” where there is none', () => {
    expect(failureSentence('timed-out', OPENAI)).toBe('OpenAI took too long to answer.')
    expect(failureSentence('timed-out', null)).toBe('The model’s provider took too long to answer.')
    expect(failureSentence('connection-error', null)).toBe('Could not reach the model’s provider.')
  })

  it('says that Google limits a project without billing the same way, and nobody else does', () => {
    expect(failureSentence('rate-limited', GOOGLE)).toMatch(/^Google is limiting .* billing/)
    expect(failureSentence('rate-limited', OPENAI)).not.toMatch(/billing/)
  })
})
