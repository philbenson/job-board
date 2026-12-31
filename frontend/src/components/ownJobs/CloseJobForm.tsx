import { EditForm } from '../controls/EditForm.tsx'
import { DayField } from '../controls/Fields.tsx'
import type { OnUnsent } from '../controls/useUnsent.ts'
import { type SaveOutcome, useFormFields } from '../controls/useFormFields.ts'
import { DAY_TO_COME, isToCome, todayHere } from '../wording/dayText.ts'

/** Asks for the day that a job of the person's own closed, which is today until they say. */
export function CloseJobForm({
  about,
  held,
  onSave,
  onUnsent,
  onCancel,
}: {
  about: string
  held: boolean
  onSave: (day: string) => Promise<SaveOutcome>
  onUnsent: OnUnsent
  onCancel: () => void
}) {
  const fields = useFormFields(
    { closed_on: 'Day it closed' },
    { closed_on: todayHere() },
    held,
    onUnsent,
  )
  const day = fields.typed.closed_on

  const submit = async (): Promise<void> => {
    let wrong = ''
    if (day === '') {
      wrong = 'Choose the day it closed.'
    } else if (isToCome(day)) {
      wrong = DAY_TO_COME
    }
    if (!fields.stops(wrong === '' ? {} : { closed_on: wrong })) {
      fields.settle(await onSave(day))
    }
  }

  return (
    <EditForm
      name={`Close ${about}`}
      fields={fields}
      save="Close it"
      about={about}
      held={held}
      onSave={() => {
        void submit()
      }}
      onCancel={onCancel}
    >
      <DayField {...fields.field('closed_on')} latest={todayHere()} />
    </EditForm>
  )
}
