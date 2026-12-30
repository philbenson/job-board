import { useEffect } from 'react'

/**
 * Has the browser ask, in its own words, before the page is left, closed or loaded
 * again, while `wouldBeLost` says that something typed is nowhere but on the page. The
 * browser asks no more once the panel that calls this has left the page.
 */
export function useAskBeforeLeaving(wouldBeLost: boolean): void {
  useEffect(() => {
    if (!wouldBeLost) {
      return
    }
    const ask = (leaving: BeforeUnloadEvent) => {
      leaving.preventDefault()
    }
    window.addEventListener('beforeunload', ask)
    return () => {
      window.removeEventListener('beforeunload', ask)
    }
  }, [wouldBeLost])
}
