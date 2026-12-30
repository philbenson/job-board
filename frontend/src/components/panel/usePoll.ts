import { useEffect, useRef } from 'react'
import { whenVisible } from './whenVisible.ts'

const POLL_INTERVAL_MS = 2_000

export const LOST_TOUCH = 'Lost touch with the service; still trying'

/**
 * Reads something the service runs again and again while it is `running`: two seconds
 * after each read answers, one read at a time, none while the page is hidden and one at
 * once when it shows again, a newer read aborting the one in flight.
 *
 * `read` asks once, shows what came, and resolves to whether asking again can bring
 * anything else. It is false only for a failure that asking again cannot mend, and the
 * next read is then that of the page showing again. Never resolve to false because the
 * run has ended: `running` alone ends the reading. Another run may begin before the
 * page has shown that the last one ended, and would then not be read. Where several can
 * run at once, `running` is how many do. A new count takes up a reading that had
 * stopped, for the run that has begun.
 */
export function usePoll(
  running: boolean | number,
  read: (signal: AbortSignal) => Promise<boolean>,
): void {
  // The page's latest `read`, so a new one does not start the wait over.
  const latest = useRef(read)
  useEffect(() => {
    latest.current = read
  })

  const goOn = useRef<(() => void) | null>(null)
  const anyRuns = Number(running) > 0

  useEffect(() => {
    if (!anyRuns) {
      return
    }
    let controller: AbortController | undefined
    let timer: ReturnType<typeof setTimeout> | undefined
    let stopped = false
    // Whether the count changed since the last read was sent, which has the reading go
    // on whatever that read resolves to.
    let changed = false

    function readNow(): void {
      stopped = false
      changed = false
      clearTimeout(timer)
      controller?.abort()
      controller = new AbortController()
      const { signal } = controller
      void latest.current(signal).then((goesOn) => {
        if (signal.aborted) {
          return
        }
        if (goesOn || changed) {
          readLater()
        } else {
          stopped = true
        }
      })
    }

    function readLater(): void {
      timer = setTimeout(() => {
        if (document.visibilityState === 'visible') {
          readNow()
        }
      }, POLL_INTERVAL_MS)
    }

    goOn.current = () => {
      changed = true
      if (stopped) {
        stopped = false
        readLater()
      }
    }

    readLater()
    const stop = whenVisible(readNow)
    return () => {
      goOn.current = null
      stop()
      clearTimeout(timer)
      controller?.abort()
    }
  }, [anyRuns])

  useEffect(() => {
    goOn.current?.()
  }, [running])
}
