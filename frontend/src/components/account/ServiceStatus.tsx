import { useEffect, useState } from 'react'
import { fetchHealth } from '../../api/health.ts'
import { askInView } from '../panel/askInView.ts'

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

  useEffect(
    () =>
      askInView(
        async (signal) => {
          const health = await fetchHealth(signal)
          // An aborted check has been replaced by a newer one, or belongs to an
          // effect that has been cleaned up. Strict mode's rehearsal unmount and
          // remount keeps this component and its state, so showing that answer
          // would replace the live check's.
          if (health === 'aborted') {
            return false
          }
          setShown(health === 'ok' ? 'ok' : 'unavailable')
          return true
        },
        () => {
          setShown('checking')
        },
      ),
    [],
  )

  return <p role="status">{MESSAGES[shown]}</p>
}
