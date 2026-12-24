import { useAuth } from '@clerk/react'
import { useEffect, useRef, useState } from 'react'
import { readStanding, type Standing } from '../api/standing.ts'
import { withToken } from '../api/withToken.ts'

// A mark, a star or an update on an application touches a few rows, so a reply
// slower than this is no reply. The read after a lost answer has as long again,
// since the change may have used all of its own.
const EXCHANGE_TIMEOUT_MS = 5_000

type Send<T> = (token: string, signal: AbortSignal) => Promise<T>

/**
 * How the lead stands after a change that had no answer: "unsent" when the
 * change never left the page, and "unknown" when this had no answer either.
 */
export type Looked = { stands: Standing | 'unsent' | 'unknown' }

/**
 * Sends one change at a time, of a mark, a star or an update on an application.
 * `held` while one runs, for the buttons that would send another. `ask` resolves
 * to what its request came to, or to null when there is nothing to say: another
 * was running, or the panel has gone. `askOrLook` is the same for a change of
 * the mark or the star on one lead, but that a change with no answer, which may
 * have been made all the same, is followed by one read of how that lead stands,
 * before anything else can be sent.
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

  async function holding<T>(
    run: (signal: AbortSignal) => Promise<T | 'aborted'>,
  ): Promise<T | null> {
    const signal = lifetime.current?.signal
    if (signal === undefined || held) {
      return null
    }
    setHeld(true)
    const outcome = await run(signal)
    if (outcome === 'aborted') {
      return null
    }
    setHeld(false)
    return outcome
  }

  function exchange<T>(signal: AbortSignal, send: Send<T>) {
    return withToken(getToken, EXCHANGE_TIMEOUT_MS, signal, send, 'unavailable')
  }

  function ask<T>(send: Send<T>): Promise<T | 'unavailable' | null> {
    return holding<T | 'unavailable'>((signal) => exchange(signal, send))
  }

  function askOrLook<T>(
    postingId: number,
    send: Send<T | 'unavailable'>,
  ): Promise<T | Looked | null> {
    return holding<T | Looked>(async (signal) => {
      const change = { sent: false }
      const outcome = await exchange(signal, (token, askSignal) => {
        change.sent = true
        return send(token, askSignal)
      })
      if (outcome !== 'unavailable') {
        return outcome
      }
      if (!change.sent) {
        return { stands: 'unsent' }
      }
      const standing = await exchange(signal, (token, askSignal) =>
        readStanding(token, postingId, askSignal),
      )
      if (standing === 'aborted') {
        return standing
      }
      return { stands: standing === 'unavailable' ? 'unknown' : standing }
    })
  }

  return { held, ask, askOrLook }
}
