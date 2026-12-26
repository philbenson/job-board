import { describe, expect, it } from 'vitest'
import { asStored, resumeAsStored } from './storedText.ts'

describe('a text as the backend stores it', () => {
  it.each([
    ['line breaks of every kind', 'one\r\ntwo\rthree\nfour', 'one\ntwo\nthree\nfour'],
    ['space around it', ' \n\tone\n ', 'one'],
    ['letters in parts', 'cafe\u0301', 'caf\u00e9'],
    ['nothing but space', ' \r\n\t', ''],
  ])('is the same for both kinds, with %s', (_, written, stored) => {
    expect(asStored(written)).toBe(stored)
    expect(resumeAsStored(written)).toBe(stored)
  })

  it('loses the spaces at the ends of lines, and the blank lines after the first, only for a resume', () => {
    const written = 'Skills \t\n \n\t\n\nGo,  Rust\n  since 2019'

    expect(asStored(written)).toBe(written)
    expect(resumeAsStored(written)).toBe('Skills\n\nGo,  Rust\n  since 2019')
  })

  it('is another resume once its lines are divided anew', () => {
    expect(resumeAsStored('Go\nRust')).not.toBe(resumeAsStored('Go Rust'))
  })
})
