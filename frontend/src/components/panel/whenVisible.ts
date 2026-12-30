/**
 * Runs `run` each time the page comes back into view, since a page left open in
 * a background tab would otherwise go on showing what was true long before.
 * Returns what ends that, for an effect to call as it is cleaned up.
 */
export function whenVisible(run: () => void): () => void {
  const runIfVisible = (): void => {
    if (document.visibilityState === 'visible') {
      run()
    }
  }
  document.addEventListener('visibilitychange', runIfVisible)
  return () => {
    document.removeEventListener('visibilitychange', runIfVisible)
  }
}
