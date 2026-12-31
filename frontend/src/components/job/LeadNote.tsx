import { useAuth } from '@clerk/react'
import { useEffect, useRef, useState } from 'react'
import { type JobNote, readJobNote } from '../../api/jobNotes.ts'
import type { Lead } from '../../api/leads.ts'
import { failed, whyNot } from '../../api/request.ts'
import { NamedLines } from './NamedLines.tsx'
import { noteLines, stillWeighingText } from './noteText.tsx'
import { spokenPosting } from './spokenPosting.ts'
import { WebLink } from './WebLink.tsx'

const NOT_READ = 'Could not load your note. Close it and open it again to try.'

/** An open note: being read, not read and why, or what is kept. */
type Shown = 'reading' | { problem: string } | { kept: JobNote | null }

/**
 * What the person keeps beside a job: why they are still weighing it, and a button that
 * shows the rest and closes it again, which keeps focus. A job with no note shows
 * nothing. `listed` is the row of the list that says whether there is one.
 *
 * The note is read each time it is opened, so what was written in another tab shows
 * then. Nothing here writes one.
 *
 * The status and alert lines stay while it is open, for the reason `StatusLine` gives.
 */
export function LeadNote({
  lead,
  listed,
  under,
}: {
  lead: Lead
  listed: { still_weighing: string | null; noted: boolean }
  /** The level of the heading of the job. */
  under: 'h3' | 'h4'
}) {
  const { getToken } = useAuth()
  const [shown, setShown] = useState<Shown | null>(null)
  const asked = useRef<AbortController>(undefined)
  useEffect(
    () => () => {
      asked.current?.abort()
    },
    [],
  )
  if (!listed.noted) {
    return null
  }
  const Heading = under === 'h3' ? 'h4' : 'h5'
  const offer = shown === null ? 'Show your note' : 'Close your note'

  async function openOrClose(): Promise<void> {
    asked.current?.abort()
    if (shown !== null) {
      setShown(null)
      return
    }
    const { signal } = (asked.current = new AbortController())
    setShown('reading')
    const read = await readJobNote(getToken, lead.posting_id, signal)
    if (read !== 'aborted') {
      setShown(failed(read) ? { problem: whyNot(read, NOT_READ) } : read)
    }
  }

  return (
    <>
      {listed.still_weighing !== null && <p>{stillWeighingText(listed.still_weighing)}</p>}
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
          <Heading>Your note</Heading>
          <p role="status">{shown === 'reading' ? 'Loading your note…' : ''}</p>
          <p role="alert">{typeof shown === 'object' && 'problem' in shown ? shown.problem : ''}</p>
          {typeof shown === 'object' && 'kept' in shown && <Kept kept={shown.kept} />}
        </>
      )}
    </>
  )
}

/** Every word of it is shown as text, with the line breaks it was written with. */
function Kept({ kept }: { kept: JobNote | null }) {
  if (kept === null) {
    return <p>You keep nothing beside this job any more.</p>
  }
  const lines = noteLines(kept)
  return (
    <>
      {kept.note !== null && <p className="said">{kept.note}</p>}
      {lines.length > 0 && (
        <ul>
          {lines.map((line, place) => (
            <li key={place}>{line}</li>
          ))}
        </ul>
      )}
      <NamedLines
        name="What the application form asks"
        lines={kept.application_form?.questions ?? null}
      />
      <NamedLines
        name="Further links"
        lines={
          kept.further_links?.map(({ name, url }) => (
            <WebLink key={url} to={url}>
              {name}
            </WebLink>
          )) ?? null
        }
      />
    </>
  )
}
