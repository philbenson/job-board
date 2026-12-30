import { useCallback, useState } from 'react'

/** The words of a live line, and how many times it has been given any. */
export type StatusWords = { words: string; times: number }

/**
 * The words of a live line that may be given the same ones twice running, and
 * what gives it them, or with an empty string clears it. `times` is what
 * `StatusLine` draws the words anew by.
 */
export function useStatusLine(): [StatusWords, (words: string) => void] {
  const [said, setSaid] = useState<StatusWords>({ words: '', times: 0 })
  const say = useCallback((words: string) => {
    setSaid((before) => {
      if (words === '') {
        return before.words === '' ? before : { ...before, words }
      }
      return { words, times: before.times + 1 }
    })
  }, [])
  return [said, say]
}
