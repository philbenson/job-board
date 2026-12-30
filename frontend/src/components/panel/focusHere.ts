/**
 * Whether keyboard focus is inside `area`, or on nothing, as when the control
 * that held it has left the page. Asked before focus is moved on the answer to
 * a request: anywhere else, the person has gone on to something, and what they
 * type next must not land in another box.
 */
export function focusHere(area: Element | null): boolean {
  const focused = document.activeElement
  return focused === null || focused === document.body || (area?.contains(focused) ?? false)
}
