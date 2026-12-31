import type { ReactNode, Ref } from 'react'
import type { Lead } from '../../api/leads.ts'
import { spokenPosting } from './spokenPosting.ts'
import type { KeptBeside } from './useKeptBeside.ts'

/**
 * A button that shows what the person keeps beside a job and closes it again, which keeps
 * focus. Where nothing is kept, `offer` is what the button offers to write in its place.
 * While something is `written`, the button is away, since closing would lose the words.
 * `children` is given what was read.
 *
 * The status and alert lines stay while it is open, for the reason `StatusLine` gives.
 */
export function KeptBesideJob<Kept>({
  lead,
  under,
  what,
  offer,
  written,
  beside: { open },
  button,
  onPress,
  children,
}: {
  lead: Lead
  /** The level of the heading of the job. */
  under: 'h3' | 'h4'
  what: 'note' | 'documents'
  offer: string | null
  written: boolean
  beside: KeptBeside<Kept>
  button: Ref<HTMLButtonElement>
  onPress: () => void
  children: (kept: Kept) => ReactNode
}) {
  const Heading = under === 'h3' ? 'h4' : 'h5'
  const does = open === null ? (offer ?? `Show your ${what}`) : `Close your ${what}`
  return (
    <>
      {!written && (
        <p>
          <button
            ref={button}
            type="button"
            aria-label={`${does} on ${spokenPosting(lead)}`}
            onClick={onPress}
          >
            {does}
          </button>
        </p>
      )}
      {open !== null && (
        <>
          <Heading>Your {what}</Heading>
          <p role="status">{open.doing}</p>
          <p role="alert">{open.problem}</p>
          {open.read !== undefined && children(open.read.kept)}
        </>
      )}
    </>
  )
}
