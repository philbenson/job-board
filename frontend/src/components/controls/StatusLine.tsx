import { Fragment } from 'react'
import type { StatusWords } from './useStatusLine.ts'

/**
 * A line that stays on the page and changes its words, which is what a screen
 * reader announces. The words are put in the page anew each time the line is
 * given some, even the ones it already shows: a person who presses Add again
 * after a refusal would otherwise hear nothing, as if the button were dead.
 */
export function StatusLine({
  words,
  times,
  role = 'status',
}: StatusWords & { role?: 'status' | 'alert' }) {
  return (
    <p role={role}>
      <Fragment key={times}>{words}</Fragment>
    </p>
  )
}
