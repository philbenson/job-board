import { WORKPLACE_NAMES } from '../../api/leads.ts'
import type { Correction, OwnJobAsSaid } from '../../api/ownJobs.ts'
import { MAX_JOB_TEXT_LENGTH } from '../../api/serviceLimits.ts'
import { EditForm } from '../controls/EditForm.tsx'
import {
  type Choice,
  ChoiceField,
  DayField,
  LongTextField,
  TextField,
} from '../controls/Fields.tsx'
import { FoldedFields } from '../controls/FoldedFields.tsx'
import type { OnUnsent } from '../controls/useUnsent.ts'
import { type SaveOutcome, useFormFields } from '../controls/useFormFields.ts'
import { todayHere } from '../wording/dayText.ts'
import {
  JOB_LABELS,
  type JobField,
  NOTHING_TYPED,
  READ_BY_A_RATING,
  saidBy,
  typedFrom,
  wrongWith,
} from './ownJobFields.ts'

const WORKPLACES: readonly Choice<string>[] = [
  ['', 'Not said'],
  ...Object.entries(WORKPLACE_NAMES),
]
const RARER: readonly JobField[] = [
  'location',
  'workplace',
  'pay_summary',
  'url',
  'published_on',
  'found_on',
]
const NOT_RATED_AGAIN =
  'This job was already sent to be rated, and is not sent again. Its rating stays as it is, whatever you change here.'

/**
 * What the person says of a job of their own, to add one or to correct `job`. A
 * correction sends only the fields that they changed, so that one made in another tab
 * stays. `onSave` is told of those by name, and asks nothing when there are none.
 */
export function OwnJobForm({
  job = null,
  name,
  save,
  about,
  held,
  onSave,
  onUnsent,
  onCancel,
}: {
  job?: OwnJobAsSaid | null
  name: string
  save?: string
  about: string
  held: boolean
  onSave: (says: Correction) => Promise<SaveOutcome>
  onUnsent?: OnUnsent
  onCancel?: () => void
}) {
  const start = job === null ? NOTHING_TYPED : typedFrom(job)
  const fields = useFormFields(JOB_LABELS, start, held, onUnsent)
  const { typed, changed, field } = fields
  const today = todayHere()
  const latest = (day: string): string => (day > today ? day : today)

  const submit = async (): Promise<void> => {
    if (!fields.stops(wrongWith(typed, job === null ? null : start))) {
      fields.settle(await onSave(saidBy(typed, changed)))
    }
  }

  return (
    <EditForm
      name={name}
      fields={fields}
      save={save}
      about={about}
      held={held}
      onSave={() => {
        void submit()
      }}
      onCancel={onCancel}
    >
      <TextField {...field('title')} />
      <TextField {...field('company')} />
      <LongTextField
        {...field('description')}
        cap={MAX_JOB_TEXT_LENGTH}
        rows={8}
        note="Paste what the posting says. A job without its text is not rated."
      />
      <FoldedFields
        name="Place, pay, address and days"
        filled={RARER.some((one) => start[one] !== '')}
        refused={fields.refusedIn(RARER)}
      >
        <TextField {...field('location')} />
        <ChoiceField {...field('workplace')} options={WORKPLACES} />
        <TextField {...field('pay_summary')} />
        <TextField
          {...field('url')}
          type="url"
          note="No other person who uses this service sees it, and the service never opens it. Give the posting’s public address, not a private link from an email or from an application of yours."
        />
        <DayField {...field('published_on')} latest={latest(start.published_on)} />
        <DayField
          {...field('found_on')}
          latest={latest(start.found_on)}
          note={job === null ? 'Left empty, it is today.' : undefined}
        />
      </FoldedFields>
      {job !== null && (
        <p role="status">
          {job.rated && changed.some((one) => READ_BY_A_RATING.has(one)) ? NOT_RATED_AGAIN : ''}
        </p>
      )}
    </EditForm>
  )
}
