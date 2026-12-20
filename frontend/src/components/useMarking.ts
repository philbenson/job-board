import { useAuth } from '@clerk/react'
import { useEffect, useRef, useState } from 'react'
import { withToken } from '../api/withToken.ts'

// A mark, a star or an update on an application touches a few rows, so a reply
// slower than this is no reply.
const EXCHANGE_TIMEOUT_MS = 5_000

/**
 * Sends one change at a time, of a mark, a star or an update on an application.
 * `held` while one runs, for the buttons that would send another. `ask` resolves
 * to what its request came to, or to null when there is nothing to say: another
 * was running, or the panel has gone.
 */
export function useMarking() {
  const { getToken } = useAuth()
  const [held, setHeld] = useState(false)
  // Aborted when the panel goes, so no answer lands on a panel that has gone.
  const lifetime = useRef<AbortController | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    lifetime.current = controller
    return () => {
      controller.abort()
    }
  }, [])

  async function ask<T>(
    send: (token: string, signal: AbortSignal) => Promise<T>,
  ): Promise<T | 'unavailable' | null> {
    const signal = lifetime.current?.signal
    if (signal === undefined || held) {
      return null
    }
    setHeld(true)
    const outcome = await withToken(getToken, EXCHANGE_TIMEOUT_MS, signal, send, 'unavailable')
    if (outcome === 'aborted') {
      return null
    }
    setHeld(false)
    return outcome
  }

  return { held, ask }
}
