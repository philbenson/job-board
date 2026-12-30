import { useAuth } from '@clerk/react'
import { useEffect, useRef, useState } from 'react'
import { failed, isFinal, type Outcome, type Refused, whyNot } from '../../api/request.ts'
import { readStanding, type Standing } from '../../api/standing.ts'

type Send<T> = (signal: AbortSignal) => Promise<T | 'aborted'>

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
 * before anything else can be sent. A `send` that has read that itself resolves
 * to it.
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

  async function ask<T>(send: Send<T>): Promise<T | null> {
    const signal = lifetime.current?.signal
    if (signal === undefined || held) {
      return null
    }
    setHeld(true)
    const outcome = await send(signal)
    if (outcome === 'aborted') {
      return null
    }
    setHeld(false)
    return outcome
  }

  function askOrLook<T>(
    postingId: number,
    send: (signal: AbortSignal) => Promise<Outcome<T> | Looked>,
  ): Promise<T | Refused | Looked | null> {
    return ask<T | Refused | Looked>(async (signal) => {
      const outcome = await send(signal)
      if (isFinal(outcome)) {
        return { refused: whyNot(outcome, '') }
      }
      if (outcome === 'not-sent') {
        return { stands: 'unsent' }
      }
      if (outcome !== 'unknown') {
        return outcome
      }
      const standing = await readStanding(getToken, postingId, signal)
      if (standing === 'aborted') {
        return standing
      }
      if (isFinal(standing)) {
        return { refused: whyNot(standing, '') }
      }
      return { stands: failed(standing) ? 'unknown' : standing }
    })
  }

  return { getToken, held, ask, askOrLook }
}
