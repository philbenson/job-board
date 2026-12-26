import { useEffect, useState } from 'react'
import { fetchHealth } from '../api/health.ts'
import { whenVisible } from './whenVisible.ts'

// How long after a check answers the next one goes.
const CHECK_INTERVAL_MS = 60_000

type Shown = 'checking' | 'ok' | 'unavailable'

const MESSAGES: Record<Shown, string> = {
  checking: 'Checking the service…',
  ok: 'Service is up',
  unavailable: 'Service is unavailable',
}

/**
 * Asks the backend on mount, each time the page comes back into view, and every
 * minute while it stays there, and says whether it answered. Only the newest
 * check is ever shown. One made while the page stays in view shows nothing until
 * it answers, so that a screen reader hears of it only if something changed.
 */
export function ServiceStatus() {
  const [shown, setShown] = useState<Shown>('checking')

  useEffect(() => {
    let controller: AbortController | undefined
    let timer: ReturnType<typeof setTimeout> | undefined

    function check() {
      clearTimeout(timer)
      controller?.abort()
      controller = new AbortController()
      void fetchHealth(controller.signal).then((health) => {
        // An aborted check has been replaced by a newer one, or belongs to an
        // effect that has been cleaned up. Strict mode's rehearsal unmount and
        // remount keeps this component and its state, so showing that answer
        // would replace the live check's.
        if (health !== 'aborted') {
          setShown(health === 'ok' ? 'ok' : 'unavailable')
          checkLater()
        }
      })
    }

    // Hidden by then, the page checks as it comes back into view.
    function checkLater() {
      timer = setTimeout(() => {
        if (document.visibilityState === 'visible') {
          check()
        }
      }, CHECK_INTERVAL_MS)
    }

    check()
    const stop = whenVisible(() => {
      setShown('checking')
      check()
    })
    return () => {
      stop()
      clearTimeout(timer)
      controller?.abort()
    }
  }, [])

  return <p role="status">{MESSAGES[shown]}</p>
}
