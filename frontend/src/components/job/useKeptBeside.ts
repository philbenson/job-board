import { useAuth } from '@clerk/react'
import { useEffect, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { failed, type GetToken, type Outcome, whyNot } from '../../api/request.ts'
import { type OnUnsent, useUnsent } from '../controls/useUnsent.ts'

/** What stands open: what was read last, if anything was, and what is being done. */
type Open<Kept> = { read?: { kept: Kept } | undefined; doing: string; problem: string }

export type KeptBeside<Kept> = {
  /** Null while it is closed. */
  open: Open<Kept> | null
  /** Opens it with what is kept now, on the page by the time this resolves, or null. */
  read: () => Promise<{ kept: Kept } | null>
  /**
   * Runs a request, said as `doing`, and resolves to its answer, or to null when the job has
   * left the page. Every control is to be held while one runs.
   */
  send: <Came>(
    doing: string,
    ask: (getToken: GetToken, signal: AbortSignal) => Promise<Outcome<Came>>,
  ) => Promise<Exclude<Outcome<Came>, 'aborted'> | null>
  /** Shows what a save has left, or what is kept now with a `problem` beside it. */
  show: (kept: Kept, problem?: string) => void
  close: () => void
}

/**
 * What a person keeps beside one job, as it is read, shown and changed. It is read each time
 * it is opened, again as a form to change it opens, and again before the question that empties
 * or removes it, so what was written in another tab shows then. While it is open, `onOpen` keeps the job on the page.
 */
export function useKeptBeside<Kept>(
  postingId: number,
  what: 'note' | 'documents',
  readKept: (
    getToken: GetToken,
    postingId: number,
    signal: AbortSignal,
  ) => Promise<Outcome<{ kept: Kept }>>,
  onOpen: OnUnsent,
): KeptBeside<Kept> {
  const { getToken } = useAuth()
  const [open, setOpen] = useState<Open<Kept> | null>(null)
  useUnsent(open !== null, onOpen)
  const asked = useRef<AbortController>(undefined)
  useEffect(
    () => () => {
      asked.current?.abort()
    },
    [],
  )

  const send: KeptBeside<Kept>['send'] = async (doing, ask) => {
    const { signal } = (asked.current = new AbortController())
    setOpen((now) => ({ read: now?.read, doing, problem: '' }))
    const answer = await ask(getToken, signal)
    if (answer === 'aborted') {
      return null
    }
    setOpen((now) => now && { ...now, doing: '' })
    return answer as Exclude<typeof answer, 'aborted'>
  }

  const show = (kept: Kept, problem = ''): void => {
    flushSync(() => {
      setOpen({ read: { kept }, doing: '', problem })
    })
  }

  return {
    open,
    send,
    show,
    read: async () => {
      const answer = await send(`Loading your ${what}…`, (token, signal) =>
        readKept(token, postingId, signal),
      )
      if (answer === null) {
        return null
      }
      if (failed(answer)) {
        setOpen((now) => now && { ...now, problem: whyNot(answer, notRead(what, now.read)) })
        return null
      }
      show(answer.kept)
      return answer
    },
    close: () => {
      asked.current?.abort()
      setOpen(null)
    },
  }
}

function notRead(what: 'note' | 'documents', shown: object | undefined): string {
  const it = what === 'note' ? 'it' : 'them'
  const again = shown === undefined ? `Close ${it} and open ${it} again to try.` : 'Try again.'
  return `Could not load your ${what}. ${again}`
}
