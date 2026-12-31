import { useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { type JobNote, NOTHING_NOTED, readJobNote, writeJobNote } from '../../api/jobNotes.ts'
import type { Lead } from '../../api/leads.ts'
import type { RefusedFields } from '../../api/refusals.ts'
import { failed, type NoAnswer, whyNot } from '../../api/request.ts'
import { Confirm } from '../controls/Confirm.tsx'
import { focusHere } from '../controls/focusHere.ts'
import type { SaveOutcome } from '../controls/useFormFields.ts'
import { KeptBesideJob } from './KeptBesideJob.tsx'
import { NamedLines } from './NamedLines.tsx'
import { NoteForm } from './NoteForm.tsx'
import { type NoteField, noteSaid, refusedBeside, type TypedNote } from './noteFields.ts'
import { NOTE_GOES_TO, noteLines, stillWeighingText } from './noteText.tsx'
import { spokenPosting } from './spokenPosting.ts'
import { useKeptBeside } from './useKeptBeside.ts'
import { WebLink } from './WebLink.tsx'
import type { WritingBeside } from './writingBeside.ts'

const NOT_SAVED = 'Your note was not saved. Try again.'
const SAVE_UNSURE =
  'Could not tell whether your note was saved. Save it again: it is safe to press twice.'
const NOT_EMPTIED = 'Your note was not emptied. Try again.'
const EMPTY_UNSURE =
  'Could not tell whether your note was emptied. Try again: it is safe to press twice.'

/**
 * What the person keeps beside a job: why they are still weighing it, and the rest of the
 * note behind a button, where it is written, changed and emptied. `listed` is the row of the
 * list that says whether there is one.
 *
 * The service takes a whole note in the place of the one it has. So the form is filled from a
 * read made as it opens, and the note is read once more as it is saved: only the parts that
 * were changed here are then sent as typed.
 *
 * Focus goes to the button that shows the note once what held it has left the page, unless the
 * person has gone on to something else.
 */
export function LeadNote({
  lead,
  listed,
  under,
  beside: { onOpen, onUnsent, onWritten },
}: {
  lead: Lead
  listed: { still_weighing: string | null; noted: boolean }
  /** The level of the heading of the job. */
  under: 'h3' | 'h4'
  beside: WritingBeside
}) {
  const postingId = lead.posting_id
  const beside = useKeptBeside(postingId, 'note', readJobNote, onOpen)
  const [doing, setDoing] = useState<'write' | 'empty' | null>(null)
  const [problem, setProblem] = useState('')
  const area = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const emptyButton = useRef<HTMLButtonElement>(null)
  const about = `your note on ${spokenPosting(lead)}`
  const held = beside.open !== null && beside.open.doing !== ''

  const write = async (): Promise<void> => {
    if ((await beside.read()) !== null) {
      const wasHere = focusHere(area.current)
      flushSync(() => {
        setDoing('write')
      })
      if (wasHere) {
        area.current?.querySelector<HTMLElement>('form textarea')?.focus()
      }
    }
  }

  const backTo = (place: () => HTMLElement | null | undefined, change: () => void): void => {
    const wasHere = focusHere(area.current)
    flushSync(() => {
      setProblem('')
      setDoing(null)
      change()
    })
    if (wasHere) {
      place()?.focus()
    }
  }

  const press = (): void => {
    if (beside.open !== null) {
      setDoing(null)
      beside.close()
    } else if (listed.noted) {
      void beside.read()
    } else {
      void write()
    }
  }

  /** Puts a note in the place of the one there was, and shows it. */
  const put = async (
    came: { kept: JobNote | null } | RefusedFields | NoAnswer | null,
    said: { notMade: string; unsure: string },
  ): Promise<SaveOutcome> => {
    if (came === null) {
      return null
    }
    if (failed(came)) {
      if (came === 'unknown') {
        onWritten(null)
        return { problem: said.unsure }
      }
      return {
        problem: whyNot(came, said.notMade),
        fields: typeof came === 'object' ? came.fields : undefined,
      }
    }
    const { kept } = came
    backTo(
      () => button.current,
      () => {
        beside.show(kept)
      },
    )
    const { own_fit, still_weighing } = kept ?? NOTHING_NOTED
    onWritten(
      { own_fit, still_weighing, noted: kept !== null },
      kept === null ? 'Note emptied' : 'Note saved',
    )
    return 'made'
  }

  const save = async (typed: TypedNote, changed: readonly NoteField[]): Promise<SaveOutcome> => {
    const opened = beside.open?.read?.kept ?? null
    if (changed.length === 0) {
      if (opened === null) {
        return { problem: 'Nothing was saved: every field is empty.' }
      }
      backTo(
        () => button.current,
        () => {},
      )
      return 'made'
    }
    const came = await beside.send('Saving your note…', async (getToken, signal) => {
      const now = await readJobNote(getToken, postingId, signal)
      // A read changes nothing, so one with no answer never leaves the save in doubt.
      if (now === 'aborted' || failed(now)) {
        return now
      }
      const note = noteSaid(typed, changed, now.kept ?? NOTHING_NOTED)
      return writeJobNote(getToken, postingId, note, signal)
    })
    const outcome = await put(came, { notMade: NOT_SAVED, unsure: SAVE_UNSURE })
    return outcome !== null && outcome !== 'made'
      ? { ...outcome, fields: outcome.fields && refusedBeside(outcome.fields, typed) }
      : outcome
  }

  const empty = async (): Promise<void> => {
    setProblem('')
    const came = await beside.send('Emptying your note…', (getToken, signal) =>
      writeJobNote(getToken, postingId, NOTHING_NOTED, signal),
    )
    const outcome = await put(came, { notMade: NOT_EMPTIED, unsure: EMPTY_UNSURE })
    if (outcome !== null && outcome !== 'made') {
      setProblem(outcome.problem)
    }
  }

  const buttons = (kept: JobNote | null) => (
    <p>
      <button
        type="button"
        aria-disabled={held}
        aria-label={`${kept === null ? 'Write' : 'Change'} ${about}`}
        onClick={() => {
          if (!held) {
            void write()
          }
        }}
      >
        {kept === null ? 'Write a note' : 'Change'}
      </button>
      {kept !== null && (
        <>
          {' '}
          <button
            ref={emptyButton}
            type="button"
            aria-disabled={held}
            aria-label={`Empty ${about}`}
            onClick={() => {
              if (!held) {
                setDoing('empty')
              }
            }}
          >
            Empty
          </button>
        </>
      )}
    </p>
  )

  return (
    <div ref={area}>
      {listed.still_weighing !== null && <p>{stillWeighingText(listed.still_weighing)}</p>}
      <KeptBesideJob
        lead={lead}
        under={under}
        what="note"
        offer={listed.noted ? null : 'Write a note'}
        written={doing === 'write'}
        beside={beside}
        button={button}
        onPress={press}
      >
        {(kept) =>
          doing === 'write' ? (
            <NoteForm
              kept={kept ?? NOTHING_NOTED}
              name={`Your note on ${spokenPosting(lead)}`}
              about={about}
              held={held}
              onSave={save}
              onUnsent={onUnsent}
              onCancel={() => {
                backTo(
                  () => button.current,
                  () => {
                    if (kept === null) {
                      beside.close()
                    }
                  },
                )
              }}
            />
          ) : (
            <>
              <Kept kept={kept} />
              {doing === 'empty' ? (
                <Confirm
                  question="Empty this note? All of it goes, and cannot be brought back."
                  yes="Empty it"
                  about={about}
                  held={held}
                  problem={problem}
                  onYes={() => {
                    void empty()
                  }}
                  onKeep={() => {
                    backTo(
                      () => emptyButton.current,
                      () => {},
                    )
                  }}
                />
              ) : (
                buttons(kept)
              )}
            </>
          )
        }
      </KeptBesideJob>
    </div>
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
      <p>{NOTE_GOES_TO}</p>
    </>
  )
}
