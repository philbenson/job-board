import { type JobNote, readJobNote } from '../../api/jobNotes.ts'
import type { Lead } from '../../api/leads.ts'
import { KeptBesideJob } from './KeptBesideJob.tsx'
import { NamedLines } from './NamedLines.tsx'
import { noteLines, stillWeighingText } from './noteText.tsx'
import { WebLink } from './WebLink.tsx'

/**
 * What the person keeps beside a job: why they are still weighing it, and the rest of the
 * note behind a button. A job with no note shows nothing. `listed` is the row of the list
 * that says whether there is one.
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
  if (!listed.noted) {
    return null
  }
  return (
    <>
      {listed.still_weighing !== null && <p>{stillWeighingText(listed.still_weighing)}</p>}
      <KeptBesideJob lead={lead} under={under} what="note" read={readJobNote}>
        {(kept) => <Kept kept={kept} />}
      </KeptBesideJob>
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
      <p>
        When you ask a question about your leads, the company whose model key you use can be sent
        this note. The web addresses in it that begin with https:// or www. are left out. The note
        is sent to a model for nothing else.
      </p>
    </>
  )
}
