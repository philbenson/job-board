import type { KeyboardEvent } from 'react'

/**
 * Keeps an Enter that is held down from sending a form. The button that opened
 * the form gives focus to its first box, where the same Enter goes on repeating.
 */
export function ignoreHeldEnter(event: KeyboardEvent): void {
  if (event.key === 'Enter' && event.repeat) {
    event.preventDefault()
  }
}
