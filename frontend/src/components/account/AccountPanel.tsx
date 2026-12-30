import { useAuth } from '@clerk/react'
import { useEffect, useState, type Ref } from 'react'
import { fetchMe } from '../../api/me.ts'
import { askInView } from '../panel/askInView.ts'

type Shown = 'checking' | 'recognised' | 'signed-out' | 'unconfirmed'

const MESSAGES: Record<Shown, string> = {
  checking: 'Confirming your sign-in with the service…',
  recognised: 'Signed in',
  'signed-out': 'The service did not accept your sign-in. Sign out, then sign in again.',
  unconfirmed: 'Could not confirm your sign-in with the service. This page asks again within a minute.',
}

/**
 * Sends the signed-in person's session token to the backend on mount, and again
 * each time the page comes back into view, and says what the backend made of it.
 * Only an answer changes that: a check without one, as when a computer wakes before
 * its network, says nothing of the sign-in, and ServiceStatus says whether the
 * service answers. Before the first answer the line says that there was none.
 * Either way it asks again a minute later while the page is in view. It says
 * "Signed in" only when the backend recognised the person: Clerk's own word is
 * not enough. `ref` is its line, the first of the signed-in page, for focus when
 * the person starts again.
 */
export function AccountPanel({ ref }: { ref?: Ref<HTMLParagraphElement> }) {
  const { getToken } = useAuth()
  const [shown, setShown] = useState<Shown>('checking')

  useEffect(
    () =>
      askInView(async (signal) => {
        const me = await fetchMe(getToken, signal)
        // See ServiceStatus for why an aborted check must show nothing.
        if (me === 'aborted') {
          return false
        }
        if (me === 'recognised' || me === 'signed-out') {
          setShown(me)
          return false
        }
        setShown((before) => (before === 'checking' ? 'unconfirmed' : before))
        return true
      }),
    [getToken],
  )

  return (
    <p ref={ref} role="status" tabIndex={-1}>
      {MESSAGES[shown]}
    </p>
  )
}
