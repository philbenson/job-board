import { useEffect } from 'react'

/**
 * Hears that a form holds words not sent yet, for whoever could take the form off
 * the page to leave it there. What it returns is called once the form holds none.
 */
export type OnUnsent = () => () => void

/** Tells `onUnsent` for as long as `unsent` says that words were typed and not sent. */
export function useUnsent(unsent: boolean, onUnsent: OnUnsent): void {
  useEffect(() => (unsent ? onUnsent() : undefined), [unsent, onUnsent])
}
