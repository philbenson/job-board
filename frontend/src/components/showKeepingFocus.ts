import { flushSync } from 'react-dom'

/**
 * Shows a change of the page, made by `show`, and moves keyboard focus to
 * `place` if the change took away the control that held it. Left alone, focus
 * would drop to the page, and the next Tab would start from its top.
 */
export function showKeepingFocus(place: HTMLElement | null, show: () => void): void {
  const focused = document.activeElement
  flushSync(show)
  if (focused !== null && !focused.isConnected) {
    place?.focus()
  }
}
