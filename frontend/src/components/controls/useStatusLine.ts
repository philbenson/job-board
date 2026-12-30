import { useCallback, useState } from 'react'

/** The words of a live line, and how many times it has been given any. */
export type StatusWords = { words: string; times: number }

/**
 * The words of a live line, and what gives it them, or with an empty string clears it.
 * `times` has `StatusLine` draw the words anew when the same ones are given twice
 * running.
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
