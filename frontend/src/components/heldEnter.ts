import type { KeyboardEvent } from 'react'

/**
 * Keeps an Enter that is held down from sending a form. It goes on repeating in
 * the first box, which the button that opened the form gave focus to, and in one
 * that the form emptied once it was sent, which would then be sent empty. On a
 * button that gets focus once a form has closed, it keeps the same Enter from
 * opening that form again.
 */
export function ignoreHeldEnter(event: KeyboardEvent): void {
  if (event.key === 'Enter' && event.repeat) {
    event.preventDefault()
  }
}
