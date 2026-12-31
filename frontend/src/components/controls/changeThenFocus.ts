import { flushSync } from 'react-dom'
import { focusHere } from './focusHere.ts'

/**
 * Makes a change of the page that takes away what held keyboard focus, and moves focus to
 * `place`, which is looked for once the change shows. Focus that is outside `area` stays
 * where the person has put it.
 */
export function changeThenFocus(
  area: Element | null,
  change: () => void,
  place: () => HTMLElement | null | undefined,
): void {
  const wasHere = focusHere(area)
  flushSync(change)
  if (wasHere) {
    place()?.focus()
  }
}
