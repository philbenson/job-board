import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { asStored, resumeAsStored } from './storedText.ts'

// What the service keeps of each text, which a test of its own holds it to. Read as
// the test runs, never imported: the container image type-checks this folder without
// the backend's beside it.
const path = `${import.meta.dirname}/../../../../backend/tests/stored_texts.json`
type Text = { with: string; sent: string; kept: string; kept_of_a_resume: string }
const texts = JSON.parse(readFileSync(path, 'utf8')) as Text[]

describe('a text as the backend stores it', () => {
  it.each(texts)('is what the backend keeps, with $with', ({ sent, kept, kept_of_a_resume }) => {
    expect(asStored(sent)).toBe(kept)
    expect(resumeAsStored(sent)).toBe(kept_of_a_resume)
  })

  it('is another resume once its lines are divided anew', () => {
    expect(resumeAsStored('Go\nRust')).not.toBe(resumeAsStored('Go Rust'))
  })
})
