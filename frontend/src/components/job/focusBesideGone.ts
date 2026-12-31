import { focusHere } from '../controls/focusHere.ts'
import { jobHeading } from './jobHeading.ts'

/**
 * Called before the job shown in `item` leaves its list with the button that was pressed.
 * Focus goes to the title of the next job, or, when it was the last, of the one before it,
 * or to the list's `heading` once none is left, unless the person has moved on.
 */
export function focusBesideGone(item: Element | null, heading: HTMLElement | null): void {
  if (focusHere(item)) {
    const beside = item?.nextElementSibling ?? item?.previousElementSibling
    const next = jobHeading(beside) ?? heading
    next?.focus()
  }
}
