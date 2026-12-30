import { useEffect } from 'react'

/**
 * Called when a form comes to hold words not sent yet, so that whoever could take the
 * form off the page leaves it there. What it returns is called once the form holds
 * none.
 */
export type OnUnsent = () => () => void

export function useUnsent(unsent: boolean, onUnsent: OnUnsent): void {
  useEffect(() => (unsent ? onUnsent() : undefined), [unsent, onUnsent])
}
