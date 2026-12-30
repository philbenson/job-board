import { useEffect, useId, useRef } from 'react'
import type { ModelProvider } from '../../api/modelProviders.ts'
import { focusHere } from '../controls/focusHere.ts'
import { OutsideLink } from '../controls/OutsideLink.tsx'

/**
 * Stands where the signed-in page was once the person's data is deleted, with
 * focus on its heading unless they have moved on. It asks the service for
 * nothing, since any request would make the person's row anew: only
 * `onStartAgain`, which they press, brings the page back. So `provider`, whose
 * key was saved, is what the page knew before the deletion, and null where it
 * knew of none.
 */
export function DataDeleted({
  provider,
  onStartAgain,
}: {
  provider: ModelProvider | null
  onStartAgain: () => void
}) {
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
      {provider === null ? (
        <p>
          If you had saved a model key, turn it off with the company that made it too: it goes on
          working until you do.
        </p>
      ) : (
        <p>
          Turn your {provider.name} key off on {provider.name}’s{' '}
          <OutsideLink to={provider.turn_off_page.address}>{provider.turn_off_page.name}</OutsideLink> too:
          it goes on working until you do.
        </p>
      )}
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
