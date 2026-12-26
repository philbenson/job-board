import type { KeyboardEvent } from 'react'

/**
 * Keeps an Enter that is held down from sending a form. It goes on repeating in
 * the first box, which the button that opened the form gave focus to, and in one
 * that the form emptied once it was sent, which would then be sent empty.
 */
export function ignoreHeldEnter(event: KeyboardEvent): void {
  if (event.key === 'Enter' && event.repeat) {
    event.preventDefault()
  }
}
