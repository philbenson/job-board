import { useAuth } from '@clerk/react'
import { useEffect, useState, type Ref } from 'react'
import { fetchMe } from '../api/me.ts'
import type { NoAnswer } from '../api/request.ts'
import { whenVisible } from './whenVisible.ts'

type Shown = 'checking' | 'recognised' | NoAnswer

const NOT_CONFIRMED =
  'Could not confirm your sign-in with the service. Reload the page to try again.'

const MESSAGES: Record<Shown, string> = {
  checking: 'Confirming your sign-in with the service…',
  recognised: 'Signed in',
  'signed-out': 'The service did not accept your sign-in. Sign out, then sign in again.',
  'not-sent': NOT_CONFIRMED,
  unknown: NOT_CONFIRMED,
}

/**
 * Sends the signed-in person's session token to the backend on mount, and again
 * each time the page comes back into view, and says what the backend made of it.
 * Until a later check answers it goes on saying what the last one found. It says
 * "Signed in" only when the backend recognised the person: Clerk's own word is
 * not enough. `ref` is its line, the first of the signed-in page, for focus when
 * the person starts again.
 */
export function AccountPanel({ ref }: { ref?: Ref<HTMLParagraphElement> }) {
  const { getToken } = useAuth()
  const [shown, setShown] = useState<Shown>('checking')

  useEffect(() => {
    let controller: AbortController | undefined

    function check() {
      controller?.abort()
      controller = new AbortController()
      void fetchMe(getToken, controller.signal).then((me) => {
        // An aborted check has been replaced by a newer one, or belongs to an
        // effect that has been cleaned up; see ServiceStatus for why its answer
        // must not be shown.
        if (me !== 'aborted') {
          setShown(me)
        }
      })
    }

    check()
    const stop = whenVisible(check)
    return () => {
      stop()
      controller?.abort()
    }
  }, [getToken])

  return (
    <p ref={ref} role="status" tabIndex={-1}>
      {MESSAGES[shown]}
    </p>
  )
}
