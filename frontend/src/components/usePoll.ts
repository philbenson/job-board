import { useEffect, useRef } from 'react'
import { whenVisible } from './whenVisible.ts'

// How long after a read answers the next one goes, while something runs.
const POLL_INTERVAL_MS = 2_000

/** What a page says while its newest read of something that runs has failed. */
export const LOST_TOUCH = 'Lost touch with the service; still trying'

/**
 * Reads something the service runs again and again while it is `running`: two
 * seconds after each read answers, one read at a time, none while the page is
 * hidden and one at once when it shows again, a newer read aborting the one in
 * flight, as the leads panel does. It ends when the panel leaves the page.
 *
 * `read` asks once, shows what came, and resolves to whether asking again can
 * bring anything else: when it cannot, the next read is that of the page showing
 * again. What it read ends the reading by `running` alone, since another thing
 * may begin before the page has shown that the last one ended. Where several can
 * run at once, `running` is how many do, and a change of it goes on with a reading
 * that had stopped, for the one that has begun.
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
