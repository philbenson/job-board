import type { KeyboardEvent } from 'react'

/**
 * Keeps an Enter that is held down from acting twice, since it goes on repeating
 * wherever focus moves. A form that it opened, or that it sent and so emptied, would be
 * sent empty. A button that gets focus as a form closes would open it again, and the
 * button that has focus once an item was removed would remove the next.
 */
export function ignoreHeldEnter(event: KeyboardEvent): void {
  if (event.key === 'Enter' && event.repeat) {
    event.preventDefault()
  }
}
