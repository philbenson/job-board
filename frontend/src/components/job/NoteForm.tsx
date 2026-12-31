import { useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import type { JobNote } from '../../api/jobNotes.ts'
import { HIGHEST_SCORE, LOWEST_SCORE, MAX_JOB_NOTE_LENGTH } from '../../api/serviceLimits.ts'
import { EditForm } from '../controls/EditForm.tsx'
import {
  type Choice,
  ChoiceField,
  DayField,
  LongTextField,
  TextField,
  WholeNumberField,
} from '../controls/Fields.tsx'
import { FoldedFields } from '../controls/FoldedFields.tsx'
import { type SaveOutcome, useFormFields } from '../controls/useFormFields.ts'
import type { OnUnsent } from '../controls/useUnsent.ts'
import { todayHere } from '../wording/dayText.ts'
import {
  FOLDED_FIELDS,
  LINK_ROWS,
  linkFields,
  linkRows,
  NOTE_LABELS,
  type NoteField,
  type TypedNote,
  typedFrom,
  wrongWith,
} from './noteFields.ts'
import { NOTE_GOES_TO } from './noteText.tsx'

const FITS: readonly Choice<string>[] = [
  ['', 'Not said'],
  ...Array.from({ length: HIGHEST_SCORE - LOWEST_SCORE + 1 }, (_, place) => {
    const fit = String(HIGHEST_SCORE - place)
    return [fit, `${fit} out of ${HIGHEST_SCORE}`] as const
  }),
]
const MOVES: readonly Choice<string>[] = [
  ['', 'Not said'],
  ['yes', 'Yes'],
  ['no', 'No'],
]

/**
 * All that the person keeps beside a job, to write it or to change it. `kept` is the note as
 * it was read when the form opened. `onSave` is told which fields were changed since, since
 * the others may have been changed in another tab.
 */
export function NoteForm({
  kept,
  name,
  about,
  held,
  onSave,
  onUnsent,
  onCancel,
}: {
  kept: JobNote
  name: string
  about: string
  held: boolean
  onSave: (typed: TypedNote, changed: readonly NoteField[]) => Promise<SaveOutcome>
  onUnsent: OnUnsent
  onCancel: () => void
}) {
  const [start] = useState(() => typedFrom(kept))
  const fields = useFormFields(NOTE_LABELS, start, held, onUnsent)
  const { typed, changed, field } = fields
  const [rows, setRows] = useState(() => Math.max(1, linkRows(start).length))
  const links = useRef<HTMLDivElement>(null)
  const readOn = start['application_form.read_on']
  const today = todayHere()

  const submit = async (): Promise<void> => {
    if (!fields.stops(wrongWith(typed, start))) {
      fields.settle(await onSave(typed, changed))
    }
  }

  const addRow = (): void => {
    flushSync(() => {
      setRows(rows + 1)
    })
    links.current?.querySelector<HTMLElement>(`[name="${linkFields(rows)[0]}"]`)?.focus()
  }

  return (
    <EditForm
      name={name}
      fields={fields}
      about={about}
      held={held}
      onSave={() => {
        void submit()
      }}
      onCancel={onCancel}
    >
      <LongTextField {...field('note')} cap={MAX_JOB_NOTE_LENGTH} rows={6} note={NOTE_GOES_TO} />
      <ChoiceField {...field('own_fit')} options={FITS} />
      <TextField
        {...field('still_weighing')}
        note="Left empty, the job is not one that you are still weighing."
      />
      <FoldedFields
        name="Pay, office days, moving, agency, technologies, rating as a place to work, application form and links"
        filled={FOLDED_FIELDS.some((one) => start[one] !== '')}
        refused={fields.refusedIn(FOLDED_FIELDS)}
      >
        <WholeNumberField {...field('pay_to_ask')} />
        <WholeNumberField {...field('pay_asked')} />
        <WholeNumberField {...field('posted_pay_low')} />
        <WholeNumberField {...field('posted_pay_high')} />
        <WholeNumberField {...field('office_days')} />
        <ChoiceField {...field('must_move')} options={MOVES} />
        <TextField {...field('agency')} />
        <TextField {...field('technologies')} />
        <WholeNumberField {...field('workplace_rating.score')} />
        <WholeNumberField {...field('workplace_rating.given_by')} />
        <TextField {...field('workplace_rating.whose')} />
        <TextField {...field('workplace_rating.url')} type="url" />
        <LongTextField
          {...field('application_form.questions')}
          rows={4}
          note="Those that want a written answer, one on each line."
        />
        <WholeNumberField {...field('application_form.written_answers')} />
        <WholeNumberField {...field('application_form.long_answers')} />
        <DayField {...field('application_form.read_on')} latest={readOn > today ? readOn : today} />
        <div ref={links}>
          {LINK_ROWS.slice(0, rows).map((row) => {
            const [link, url] = linkFields(row)
            return (
              <div key={row}>
                <TextField {...field(link)} />
                <TextField {...field(url)} type="url" />
              </div>
            )
          })}
          {rows < LINK_ROWS.length && (
            <button type="button" aria-label={`Add another link: ${about}`} onClick={addRow}>
              Add another link
            </button>
          )}
        </div>
      </FoldedFields>
    </EditForm>
  )
}
