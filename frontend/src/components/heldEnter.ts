import type { KeyboardEvent } from 'react'

/**
 * Keeps an Enter that is held down from sending a form. It goes on repeating in
 * the first box, which the button that opened the form gave focus to, and in one
 * that the form emptied once it was sent, which would then be sent empty.
 *
 * On a button it keeps the same Enter from pressing it: one that gets focus as a
 * form closes, and would open it again; one that gets it from the button beside it,
 * whose item was just removed; or one that keeps focus while what it removes is
 * replaced by another.
 */
export function ignoreHeldEnter(event: KeyboardEvent): void {
  if (event.key === 'Enter' && event.repeat) {
    event.preventDefault()
  }
}
