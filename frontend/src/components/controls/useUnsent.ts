import { useEffect, useEffectEvent } from 'react'

/**
 * Called when a form comes to hold words not sent yet, so that whoever could take the
 * form off the page leaves it there. What it returns is called once the form holds
 * none.
 */
export type OnUnsent = () => () => void

/** `onUnsent` may be another function at each render: it is called once as the words begin. */
export function useUnsent(unsent: boolean, onUnsent: OnUnsent): void {
  const begin = useEffectEvent(onUnsent)
  useEffect(() => (unsent ? begin() : undefined), [unsent])
}
