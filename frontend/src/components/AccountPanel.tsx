import { useAuth } from '@clerk/react'
import { useEffect, useState, type Ref } from 'react'
import { fetchMe } from '../api/me.ts'
import type { NoAnswer } from '../api/request.ts'

type Shown = 'checking' | 'recognised' | NoAnswer

const NOT_CONFIRMED = 'Could not confirm your sign-in with the service'

const MESSAGES: Record<Shown, string> = {
  checking: 'Confirming your sign-in with the service…',
  recognised: 'Signed in',
  'signed-out': 'The service did not accept your sign-in',
  'not-sent': NOT_CONFIRMED,
  unknown: NOT_CONFIRMED,
}

/**
 * Sends the signed-in person's session token to the backend once on mount and
 * says what the backend made of it. It says "Signed in" only when the backend
 * recognised the person: Clerk's own word is not enough. `ref` is its line, the
 * first of the signed-in page, for focus when the person starts again.
 */
export function AccountPanel({ ref }: { ref?: Ref<HTMLParagraphElement> }) {
  const { getToken } = useAuth()
  const [shown, setShown] = useState<Shown>('checking')

  useEffect(() => {
    const controller = new AbortController()
    void fetchMe(getToken, controller.signal).then((me) => {
      // An aborted check belongs to an effect that has been cleaned up; see
      // ServiceStatus for why its answer must not be shown.
      if (me !== 'aborted') {
        setShown(me)
      }
    })
    return () => {
      controller.abort()
    }
  }, [getToken])

  return (
    <p ref={ref} role="status" tabIndex={-1}>
      {MESSAGES[shown]}
    </p>
  )
}
