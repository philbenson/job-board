/**
 * The heading that names the job shown in `item`, for focus to go to once a
 * change has taken away the button that asked for it, or on the way back to the
 * job from elsewhere. It is a heading and not a button, since Enter pressed again,
 * or held down, presses whatever has focus by then.
 */
export function jobHeading(item: Element | null | undefined): HTMLElement | null {
  return item?.querySelector<HTMLElement>('h3, h4') ?? null
}
