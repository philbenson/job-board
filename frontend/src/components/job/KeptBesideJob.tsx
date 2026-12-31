import { useAuth } from '@clerk/react'
import { type ReactNode, useEffect, useRef, useState } from 'react'
import type { Lead } from '../../api/leads.ts'
import { failed, type GetToken, type Outcome, whyNot } from '../../api/request.ts'
import { spokenPosting } from './spokenPosting.ts'

/** What stands open: it is being read, was not read and why, or is here. */
type Shown<Kept> = 'reading' | { problem: string } | { kept: Kept }

/**
 * A button that shows what the person keeps beside a job and closes it again, which keeps
 * focus. `children` is given what was read.
 *
 * It is read each time it is opened, so what was written in another tab shows then.
 * Nothing here writes any of it.
 *
 * The status and alert lines stay while it is open, for the reason `StatusLine` gives.
 */
export function KeptBesideJob<Kept>({
  lead,
  under,
  what,
  read,
  children,
}: {
  lead: Lead
  /** The level of the heading of the job. */
  under: 'h3' | 'h4'
  what: 'note' | 'documents'
  read: (
    getToken: GetToken,
    postingId: number,
    signal: AbortSignal,
  ) => Promise<Outcome<{ kept: Kept }>>
  children: (kept: Kept) => ReactNode
}) {
  const { getToken } = useAuth()
  const [shown, setShown] = useState<Shown<Kept> | null>(null)
  const asked = useRef<AbortController>(undefined)
  useEffect(
    () => () => {
      asked.current?.abort()
    },
    [],
  )
  const Heading = under === 'h3' ? 'h4' : 'h5'
  const offer = `${shown === null ? 'Show' : 'Close'} your ${what}`

  async function openOrClose(): Promise<void> {
    asked.current?.abort()
    if (shown !== null) {
      setShown(null)
      return
    }
    const { signal } = (asked.current = new AbortController())
    setShown('reading')
    const answer = await read(getToken, lead.posting_id, signal)
    if (answer !== 'aborted') {
      setShown(failed(answer) ? { problem: whyNot(answer, notRead(what)) } : answer)
    }
  }

  return (
    <>
      <p>
        <button
          type="button"
          aria-label={`${offer} on ${spokenPosting(lead)}`}
          onClick={() => {
            void openOrClose()
          }}
        >
          {offer}
        </button>
      </p>
      {shown !== null && (
        <>
          <Heading>Your {what}</Heading>
          <p role="status">{shown === 'reading' ? `Loading your ${what}…` : ''}</p>
          <p role="alert">{typeof shown === 'object' && 'problem' in shown ? shown.problem : ''}</p>
          {typeof shown === 'object' && 'kept' in shown && children(shown.kept)}
        </>
      )}
    </>
  )
}

function notRead(what: 'note' | 'documents'): string {
  const it = what === 'note' ? 'it' : 'them'
  return `Could not load your ${what}. Close ${it} and open ${it} again to try.`
}
