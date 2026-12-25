import { afterEach, expect, it, vi } from 'vitest'
import { whenVisible } from './whenVisible.ts'

function turnThePage(state: DocumentVisibilityState): void {
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue(state)
  document.dispatchEvent(new Event('visibilitychange'))
}

afterEach(() => {
  vi.restoreAllMocks()
})

it('runs each time the page is shown again, not as it is hidden, and not after its end', () => {
  const run = vi.fn()
  const stop = whenVisible(run)
  turnThePage('hidden')
  expect(run).not.toHaveBeenCalled()
  turnThePage('visible')
  turnThePage('hidden')
  turnThePage('visible')
  expect(run).toHaveBeenCalledTimes(2)
  stop()
  turnThePage('visible')
  expect(run).toHaveBeenCalledTimes(2)
})
