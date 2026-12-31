import { useRef, useState } from 'react'
import {
  DOCUMENT_GONE,
  type JobDocument,
  readJobDocuments,
  removeJobDocument,
  replaceJobDocument,
} from '../../api/jobDocuments.ts'
import type { Lead } from '../../api/leads.ts'
import { failed } from '../../api/request.ts'
import { changeThenFocus } from '../controls/changeThenFocus.ts'
import { Confirm } from '../controls/Confirm.tsx'
import type { SaveOutcome } from '../controls/useFormFields.ts'
import { addOnce, type NewDocument } from './addOnce.ts'
import { DocumentForm } from './DocumentForm.tsx'
import {
  type DocumentField,
  documentSaid,
  type TypedDocument,
  typedFrom,
} from './documentFields.ts'
import { KeptBesideJob } from './KeptBesideJob.tsx'
import { OneDocument } from './OneDocument.tsx'
import { spokenPosting } from './spokenPosting.ts'
import { useKeptBeside } from './useKeptBeside.ts'
import { type NotMadeWords, whyNotMade } from './whyNotMade.ts'
import type { WritingBeside } from './writingBeside.ts'

const ADDING: NotMadeWords = {
  notMade: 'The document was not added. Try again.',
  unsure:
    'Could not tell whether the document was added. Save it again: it is looked for first, so that it is not added twice.',
}
const SAVING: NotMadeWords = {
  notMade: 'The document was not saved. Try again.',
  unsure:
    'Could not tell whether the document was saved. Save it again: it is safe to press twice.',
}
const REMOVING: NotMadeWords = {
  notMade: 'The document was not removed. Try again.',
  unsure:
    'Could not tell whether the document was removed. Try again: it is safe to press twice.',
}

/** One thing at a time is done to the documents of a job. A new one has no `id` yet. */
type Doing = { what: 'add' } | { what: 'change' | 'remove'; id: number }

/**
 * The documents that the person brought and keeps beside a job, behind a button: each is
 * added, changed and removed here. `listed` is the row of the list that says whether there are
 * any.
 *
 * They are read as a form opens. A change is read for once more as it is saved, and only the
 * fields that were changed here are then sent as typed, since the service takes a whole
 * document in the place of the one it has.
 *
 * A new one shows first until they are read again, which puts it where the service does.
 */
export function LeadDocuments({
  lead,
  listed,
  under,
  beside: { onOpen, onUnsent, onWritten },
}: {
  lead: Lead
  listed: { keeps_documents: boolean }
  /** The level of the heading of the job. */
  under: 'h3' | 'h4'
  beside: WritingBeside
}) {
  const postingId = lead.posting_id
  const beside = useKeptBeside(postingId, 'documents', readJobDocuments, onOpen)
  const [doing, setDoing] = useState<Doing | null>(null)
  const [problem, setProblem] = useState('')
  const adding = useRef<NewDocument>({ before: [], unanswered: [] })
  const area = useRef<HTMLDivElement>(null)
  const button = useRef<HTMLButtonElement>(null)
  const onJob = `on ${spokenPosting(lead)}`
  const held = beside.open !== null && beside.open.doing !== ''
  const shown = beside.open?.read?.kept ?? []

  const isDoing = (what: 'change' | 'remove', { id }: JobDocument) =>
    doing !== null && doing.what === what && doing.id === id

  const toggle = () => button.current
  const buttonThat = (does: string) => () =>
    area.current?.querySelector<HTMLElement>(`button[name="${does}"]`) ?? button.current

  const back = (place: () => HTMLElement | null, change = () => {}): void => {
    changeThenFocus(
      area.current,
      () => {
        setProblem('')
        setDoing(null)
        change()
      },
      place,
    )
  }

  /** Opens a form, filled from what is kept now. */
  const write = async (next: Doing): Promise<void> => {
    const now = await beside.read()
    if (now === null) {
      return
    }
    const ids = now.kept.map((one) => one.id)
    if (next.what !== 'add' && !ids.includes(next.id)) {
      back(toggle, () => {
        beside.show(now.kept, 'That document is not there any more.')
      })
      return
    }
    adding.current = { before: ids, unanswered: [] }
    changeThenFocus(
      area.current,
      () => {
        setDoing(next)
      },
      () => area.current?.querySelector<HTMLElement>('form select'),
    )
  }

  /** Shows what a change has left, and tells the list. */
  const made = (kept: JobDocument[], said: string, place: () => HTMLElement | null): void => {
    back(place, () => {
      beside.show(kept)
    })
    onWritten({ keeps_documents: kept.length > 0 }, said)
  }

  const add = async (typed: TypedDocument): Promise<SaveOutcome> => {
    const came = await beside.send('Saving the document…', (getToken, signal) =>
      addOnce(getToken, postingId, documentSaid(typed), adding.current, signal),
    )
    if (came === null) {
      return null
    }
    if (failed(came)) {
      return whyNotMade(came, ADDING, onWritten)
    }
    made([came.document, ...shown], 'Document added', toggle)
    return 'made'
  }

  const change = async (
    id: number,
    typed: TypedDocument,
    changed: readonly DocumentField[],
  ): Promise<SaveOutcome> => {
    const itsButton = buttonThat(`change-${id}`)
    if (changed.length === 0) {
      back(itsButton)
      return 'made'
    }
    const came = await beside.send('Saving the document…', async (getToken, signal) => {
      const now = await readJobDocuments(getToken, postingId, signal)
      // A read changes nothing, so one with no answer never leaves the save in doubt.
      if (now === 'aborted' || failed(now)) {
        return now
      }
      const kept = now.kept.find((one) => one.id === id)
      if (kept === undefined) {
        return DOCUMENT_GONE
      }
      const typedHere = Object.fromEntries(changed.map((name) => [name, typed[name]]))
      const document = documentSaid({ ...typedFrom(kept), ...typedHere })
      return replaceJobDocument(getToken, postingId, id, document, signal)
    })
    if (came === null) {
      return null
    }
    if (failed(came)) {
      return whyNotMade(came, SAVING, onWritten)
    }
    made(
      shown.map((one) => (one.id === id ? came.document : one)),
      'Document saved',
      itsButton,
    )
    return 'made'
  }

  const remove = async (id: number): Promise<void> => {
    setProblem('')
    const came = await beside.send('Removing the document…', (getToken, signal) =>
      removeJobDocument(getToken, postingId, id, signal),
    )
    if (came === null) {
      return
    }
    if (failed(came)) {
      setProblem(whyNotMade(came, REMOVING, onWritten).problem)
      return
    }
    made(
      shown.filter((one) => one.id !== id),
      'Document removed',
      toggle,
    )
  }

  const formOf = (one: JobDocument) => (
    <DocumentForm
      kept={one}
      name={`Change ${one.title}`}
      about={one.title}
      held={held}
      onSave={(typed, changed) => change(one.id, typed, changed)}
      onUnsent={onUnsent}
      onCancel={() => {
        back(buttonThat(`change-${one.id}`))
      }}
    />
  )

  const askToRemove = (one: JobDocument) => (
    <Confirm
      question="Remove this document? It cannot be brought back."
      yes="Remove it"
      about={one.title}
      held={held}
      problem={problem}
      onYes={() => {
        void remove(one.id)
      }}
      onKeep={() => {
        back(buttonThat(`remove-${one.id}`))
      }}
    />
  )

  const cancelNew = (): void => {
    if (adding.current.unanswered.length > 0) {
      // It may have been added, with no answer to say so.
      back(toggle)
      void beside.read()
    } else if (shown.length === 0) {
      back(toggle, beside.close)
    } else {
      back(buttonThat('add'))
    }
  }

  return (
    <div ref={area}>
      <KeptBesideJob
        lead={lead}
        under={under}
        what="documents"
        offer={listed.keeps_documents ? null : 'Add a document'}
        written={doing !== null && doing.what !== 'remove'}
        beside={beside}
        button={button}
        onPress={() => {
          if (beside.open !== null) {
            setDoing(null)
            beside.close()
          } else if (listed.keeps_documents) {
            void beside.read()
          } else {
            void write({ what: 'add' })
          }
        }}
      >
        {(documents) => (
          <>
            {documents.length === 0 && doing === null ? (
              <p>You keep no document beside this job any more.</p>
            ) : (
              <p>
                Documents here are ones that you bring yourself. They are apart from the brief and
                the tailored resume that this service can write about a job, and neither takes the
                place of one. They are sent to no AI model.
              </p>
            )}
            {doing === null && (
              <p>
                <button
                  type="button"
                  name="add"
                  aria-disabled={held}
                  aria-label={`Add a document ${onJob}`}
                  onClick={() => {
                    if (!held) {
                      void write({ what: 'add' })
                    }
                  }}
                >
                  Add a document
                </button>
              </p>
            )}
            {doing?.what === 'add' && (
              <DocumentForm
                kept={null}
                name={`A new document ${onJob}`}
                about={`a new document ${onJob}`}
                held={held}
                onSave={add}
                onUnsent={onUnsent}
                onCancel={cancelNew}
              />
            )}
            {documents.map((one) => (
              <OneDocument
                key={one.id}
                one={one}
                level={under === 'h3' ? 'h5' : 'h6'}
                form={isDoing('change', one) ? formOf(one) : null}
                asking={isDoing('remove', one) && askToRemove(one)}
                held={held}
                onDo={
                  doing === null
                    ? (what) => {
                        if (what === 'change') {
                          void write({ what, id: one.id })
                        } else {
                          setDoing({ what, id: one.id })
                        }
                      }
                    : null
                }
              />
            ))}
          </>
        )}
      </KeptBesideJob>
    </div>
  )
}
