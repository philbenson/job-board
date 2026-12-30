import '@testing-library/jest-dom/vitest'
import { act, cleanup, configure } from '@testing-library/react'
import { createRoot } from 'react-dom/client'
import { afterEach } from 'vitest'

// React puts a control on the page first and runs its effects later, as a task of their
// own. A test that waits for the control could otherwise go on before the effect that
// listens for the page coming back, or that moves focus, and fail, but only on a busy
// computer. So every wait of Testing Library's, and every step of a test's user, ends
// by rendering nothing into a root nobody sees: React runs the effects it still owes
// before it starts any render, and `act` returns once all the work it has scheduled is
// done. No timer is waited on.
const nowhere = createRoot(document.createElement('div'))

configure(({ asyncWrapper }) => ({
  asyncWrapper: async (wait) => {
    const found: unknown = await asyncWrapper(wait)
    act(() => {
      nowhere.render(null)
    })
    return found
  },
}))

// Testing Library unmounts on its own only when the runner exposes global
// hooks; this suite imports them, so each test's render is removed here.
afterEach(() => {
  cleanup()
})
