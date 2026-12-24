import { useEffect, useId, useRef } from 'react'
import { focusHere } from './focusHere.ts'
import { API_KEYS } from './KeySetup.tsx'
import { Outside } from './Outside.tsx'

/**
 * Stands where the signed-in page was once the person's data is deleted, with
 * focus on its heading unless they have moved on. It asks the service for
 * nothing, since any request would make the person's row anew: only
 * `onStartAgain`, which they press, brings the page back.
 */
export function DataDeleted({ onStartAgain }: { onStartAgain: () => void }) {
  const headingId = useId()
  const heading = useRef<HTMLHeadingElement>(null)

  useEffect(() => {
    if (focusHere(null)) {
      heading.current?.focus()
    }
  }, [])

  return (
    <section aria-labelledby={headingId}>
      <h2 id={headingId} ref={heading} tabIndex={-1}>
        Your data is deleted
      </h2>
      <p>
        If you had saved an Anthropic key, turn it off on Anthropic’s{' '}
        <Outside to={API_KEYS}>API keys page</Outside> too: it goes on working until you do.
      </p>
      <p>
        You are still signed in, and you can leave it at that. Close any other tab that has this
        service open: it may still show what was deleted, and would start a new, empty record. To
        use the service again, start again from nothing.
      </p>
      <button type="button" onClick={onStartAgain}>
        Start again
      </button>
    </section>
  )
}
