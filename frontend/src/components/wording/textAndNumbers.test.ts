import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { composed } from './textAndNumbers.ts'

// Read as the test runs, never imported: the container image type-checks this
// folder without the backend's beside it.
const path = `${import.meta.dirname}/../../../../backend/src/job_board/text/unseen_characters.py`
const ranges = /_RANGES = \(([\s\S]*?)\n\)/.exec(readFileSync(path, 'utf8'))?.[1] ?? ''
const unseen = [...ranges.matchAll(/\(0x([0-9A-F]+), 0x([0-9A-F]+)\)/g)].map(
  ([, first, last]) => [Number.parseInt(first, 16), Number.parseInt(last, 16)] as const,
)

const hexadecimal = (code: number) => code.toString(16)

describe('a text of one character that shows nothing', () => {
  it('comes to nothing for each that the backend lists', () => {
    const kept = unseen.flatMap(([first, last]) =>
      Array.from({ length: last - first + 1 }, (_, offset) => first + offset)
        .filter((code) => composed(String.fromCodePoint(code)) !== '')
        .map(hexadecimal),
    )

    expect(unseen.length).toBeGreaterThan(10)
    expect(kept).toEqual([])
  })

  it('comes to nothing for no character that the backend takes', () => {
    // Beside its list, the backend refuses white space, controls and formats. It
    // refuses marks too, but by its own version of Unicode, which may lack some of
    // this one's.
    const wrong: string[] = []
    for (let code = 0; code <= 0x10ffff; code += 1) {
      const character = String.fromCodePoint(code)
      if (
        composed(character) === '' &&
        !/[\s\p{Cc}\p{Cf}]/u.test(character) &&
        !unseen.some(([first, last]) => code >= first && code <= last)
      ) {
        wrong.push(hexadecimal(code))
      }
    }

    expect(wrong).toEqual([])
  })

  it('stays inside a text that shows something', () => {
    expect(composed(' Py\u3164thon ')).toBe('Py\u3164thon')
  })
})
