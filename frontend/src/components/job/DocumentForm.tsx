import { useState } from 'react'
import { DOCUMENT_KIND_NAMES, type JobDocument } from '../../api/jobDocuments.ts'
import { MAX_DOCUMENT_ABOUT_LENGTH, MAX_DOCUMENT_LENGTH } from '../../api/serviceLimits.ts'
import { EditForm } from '../controls/EditForm.tsx'
import {
  type Choice,
  ChoiceField,
  DayField,
  LongTextField,
  TextField,
} from '../controls/Fields.tsx'
import { type SaveOutcome, useFormFields } from '../controls/useFormFields.ts'
import type { OnUnsent } from '../controls/useUnsent.ts'
import { todayHere } from '../wording/dayText.ts'
import {
  DOCUMENT_LABELS,
  type DocumentField,
  type TypedDocument,
  typedFrom,
  wrongWith,
} from './documentFields.ts'

const KINDS: readonly Choice<string>[] = [['', 'Choose one'], ...Object.entries(DOCUMENT_KIND_NAMES)]

/**
 * A document to add, or one to change. `kept` is the one to change as it was read when the
 * form opened, and null for a new one. `onSave` is told which fields were changed since.
 */
export function DocumentForm({
  kept,
  name,
  about,
  held,
  onSave,
  onUnsent,
  onCancel,
}: {
  kept: JobDocument | null
  name: string
  about: string
  held: boolean
  onSave: (typed: TypedDocument, changed: readonly DocumentField[]) => Promise<SaveOutcome>
  onUnsent: OnUnsent
  onCancel: () => void
}) {
  const [start] = useState(() => typedFrom(kept))
  const fields = useFormFields(DOCUMENT_LABELS, start, held, onUnsent)
  const { typed, changed, field } = fields
  const today = todayHere()

  const submit = async (): Promise<void> => {
    if (!fields.stops(wrongWith(typed, start))) {
      fields.settle(await onSave(typed, changed))
    }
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
      <ChoiceField {...field('kind')} options={KINDS} />
      <TextField {...field('title')} />
      <LongTextField
        {...field('text')}
        cap={MAX_DOCUMENT_LENGTH}
        rows={12}
        note="Paste it as plain text: no file is read here."
      />
      <LongTextField
        {...field('about')}
        cap={MAX_DOCUMENT_ABOUT_LENGTH}
        rows={2}
        note="Such as a draft that was not sent. It can stay empty, and so can the day."
      />
      <DayField
        {...field('written_on')}
        latest={start.written_on > today ? start.written_on : today}
      />
    </EditForm>
  )
}
