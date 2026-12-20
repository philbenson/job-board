import { type FormEvent, useId, useState } from 'react'
import {
  isStage,
  MAX_NOTE_LENGTH,
  STAGE_NAMES,
  type Update,
  type UpdateToWrite,
} from '../api/applicationUpdates.ts'
import { todayHere } from './day.ts'
import type { Choice } from './profileChoices.ts'
import { ChoiceField } from './ProfileFields.tsx'

/** What a change came to: made, refused or failed with a sentence, or nothing to say. */
export type UpdateOutcome = 'made' | { problem: string } | null

const STAGES: readonly Choice<string>[] = [['', 'Choose one'], ...Object.entries(STAGE_NAMES)]

const NO_DAY = 'Choose the day it happened.'
const DAY_TO_COME = 'That day is after today. Choose today or a day before it.'
const NO_STAGE = 'Choose a stage.'

/**
 * The day, stage and note of an update, to add one or to correct `update`. The
 * day starts from the person's own today, which the service cannot know, so
 * the page is what refuses a day after it. What was typed stays until `onSave`
 * resolves to "made", which it does not while another change runs.
 */
export function UpdateForm({
  name,
  update,
  save,
  saveName,
  held,
  onSave,
  cancel,
}: {
  name: string
  update?: Update
  save: string
  saveName: string
  held: boolean
  onSave: (says: UpdateToWrite) => Promise<UpdateOutcome>
  cancel?: { name: string; onCancel: () => void }
}) {
  // Null until a day is chosen, so a page left open past midnight moves on.
  const [chosenDay, setChosenDay] = useState<string | null>(update?.happened_on ?? null)
  const [stage, setStage] = useState<string>(update?.stage ?? '')
  const [note, setNote] = useState(update?.note ?? '')
  const [problem, setProblem] = useState('')
  const problemId = useId()
  const today = todayHere()
  const day = chosenDay ?? today

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault()
    if (day === '' || day > todayHere()) {
      setProblem(day === '' ? NO_DAY : DAY_TO_COME)
      return
    }
    if (!isStage(stage)) {
      setProblem(NO_STAGE)
      return
    }
    setProblem('')
    const outcome = await onSave({ happened_on: day, stage, note: note.trim() || null })
    if (outcome === 'made') {
      setChosenDay(null)
      setStage('')
      setNote('')
    } else if (outcome !== null) {
      setProblem(outcome.problem)
    }
  }

  return (
    <form
      noValidate
      aria-label={name}
      aria-describedby={problem === '' ? undefined : problemId}
      onSubmit={(event) => {
        void submit(event)
      }}
    >
      <p>
        <label>
          Day{' '}
          <input
            type="date"
            max={today}
            value={day}
            readOnly={held}
            onChange={(event) => {
              setChosenDay(event.target.value)
            }}
          />
        </label>
      </p>
      <ChoiceField label="Stage" options={STAGES} value={stage} held={held} onChange={setStage} />
      <p>
        <label>
          Note (optional){' '}
          <input
            type="text"
            autoComplete="off"
            maxLength={MAX_NOTE_LENGTH}
            value={note}
            readOnly={held}
            onChange={(event) => {
              setNote(event.target.value)
            }}
          />
        </label>
      </p>
      <button type="submit" aria-disabled={held} aria-label={saveName}>
        {save}
      </button>
      {cancel !== undefined && (
        <>
          {' '}
          <button
            type="button"
            aria-disabled={held}
            aria-label={cancel.name}
            onClick={held ? undefined : cancel.onCancel}
          >
            Cancel
          </button>
        </>
      )}
      {problem !== '' && (
        <p id={problemId} role="alert">
          {problem}
        </p>
      )}
    </form>
  )
}
