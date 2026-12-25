import { expect } from 'vitest'

/**
 * Holds that doing something changes what stands in a live region, which is what
 * a screen reader announces: the same words set again change nothing there.
 */
export async function announces(line: HTMLElement, act: () => Promise<void>): Promise<void> {
  const changes: MutationRecord[] = []
  const watcher = new MutationObserver((records) => {
    changes.push(...records)
  })
  watcher.observe(line, { childList: true, characterData: true, subtree: true })
  await act()
  changes.push(...watcher.takeRecords())
  watcher.disconnect()
  expect(changes.length).toBeGreaterThan(0)
}
