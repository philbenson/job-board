import { useEffect, useRef } from 'react'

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
 * `read` asks once, shows what came, and resolves to whether to go on. It says
 * no once what it reads has ended, or its signal has aborted.
 */
export function usePoll(running: boolean, read: (signal: AbortSignal) => Promise<boolean>): void {
  // The page's latest `read`, so a new one does not start the wait over.
  const latest = useRef(read)
  useEffect(() => {
    latest.current = read
  })

  useEffect(() => {
    if (!running) {
      return
    }
    let controller: AbortController | undefined
    let timer: ReturnType<typeof setTimeout> | undefined

    function readNow(): void {
      clearTimeout(timer)
      timer = undefined
      controller?.abort()
      controller = new AbortController()
      void latest.current(controller.signal).then((goesOn) => {
        if (goesOn) {
          readLater()
        }
      })
    }

    function readLater(): void {
      if (document.visibilityState === 'visible') {
        timer = setTimeout(readNow, POLL_INTERVAL_MS)
      }
    }

    function readWhenVisible(): void {
      if (document.visibilityState === 'visible') {
        readNow()
      } else {
        clearTimeout(timer)
        timer = undefined
      }
    }

    readLater()
    document.addEventListener('visibilitychange', readWhenVisible)
    return () => {
      document.removeEventListener('visibilitychange', readWhenVisible)
      clearTimeout(timer)
      controller?.abort()
    }
  }, [running])
}
