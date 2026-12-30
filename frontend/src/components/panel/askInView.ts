import { whenVisible } from './whenVisible.ts'

const A_MINUTE_MS = 60_000

/**
 * Runs `run` once in a minute, if the page is in view then. A hidden page runs
 * nothing: whoever waits also asks as it comes back into view. Returns what ends
 * the wait, for an effect to call as it is cleaned up.
 */
export function inAMinute(run: () => void): () => void {
  const timer = setTimeout(() => {
    if (document.visibilityState === 'visible') {
      run()
    }
  }, A_MINUTE_MS)
  return () => {
    clearTimeout(timer)
  }
}

/**
 * Asks the service at once, each time the page comes back into view, and, while
 * it stays there, a minute after each time `ask` resolves to true. Each ask gives
 * up the one before it: `ask` gets a signal, and shows no answer once that is
 * aborted. `onReturn` runs before the ask that a return starts. Returns what ends
 * it all, for an effect to call as it is cleaned up.
 */
export function askInView(
  ask: (signal: AbortSignal) => Promise<boolean>,
  onReturn?: () => void,
): () => void {
  let controller: AbortController | undefined
  let stopWaiting: (() => void) | undefined

  function askNow(): void {
    stopWaiting?.()
    controller?.abort()
    controller = new AbortController()
    const { signal } = controller
    void ask(signal).then((again) => {
      if (again && !signal.aborted) {
        stopWaiting = inAMinute(askNow)
      }
    })
  }

  askNow()
  const stopWatching = whenVisible(() => {
    onReturn?.()
    askNow()
  })
  return () => {
    stopWatching()
    stopWaiting?.()
    controller?.abort()
  }
}
