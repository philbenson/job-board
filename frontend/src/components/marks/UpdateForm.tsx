import { type FormEvent, useId, useState } from 'react'
import {
  isStage,
  STAGE_NAMES,
  type Update,
  type UpdateToWrite,
} from '../../api/applicationUpdates.ts'
import { MAX_NOTE_LENGTH } from '../../api/serviceLimits.ts'
import { ignoreHeldEnter } from '../controls/ignoreHeldEnter.ts'
import type { Choice } from '../controls/profileChoices.ts'
import { ChoiceField } from '../controls/ProfileFields.tsx'
import { type OnUnsent, useUnsent } from '../controls/useUnsent.ts'
import { todayHere } from '../wording/dayText.ts'

/** What a change came to: made, refused or failed with a sentence, or nothing to say. */
export type UpdateOutcome = 'made' | { problem: string } | null

const STAGES: readonly Choice<string>[] = [['', 'Choose one'], ...Object.entries(STAGE_NAMES)]

const NO_DAY = 'Choose the day it happened.'
const DAY_TO_COME = 'That day is after today. Choose today or a day before it.'
const NO_STAGE = 'Choose a stage.'

const CHANGED = 'This update was changed somewhere else. Saving replaces it.'
const GONE = 'This update was removed somewhere else, so it can no longer be saved.'

/**
 * The day, stage and note of an update, to add one or to correct `update`. The
 * day starts from the person's own today, which the service cannot know, so
 * the page is what refuses a day after it, with focus on the field it refuses.
 * The day a correction started from is never refused: it may have been saved
 * where the date was already the next. What was typed stays until `onSave`
 * resolves to "made", which it does not while another change runs.
 *
 * A correction replaces all of the update, and the last one saved wins. So when
 * `update` is no longer as it was when the form was opened, nor as the form has
 * it, the form says so before it is saved, and when it is `gone`, that it was
 * removed.
 */
export function UpdateForm({
  name,
  update,
  gone = false,
  save,
  saveName,
  held,
  onSave,
  onUnsent,
  cancel,
}: {
  name: string
  update?: Update
  gone?: boolean
  save: string
  saveName: string
  held: boolean
  onSave: (says: UpdateToWrite) => Promise<UpdateOutcome>
  onUnsent: OnUnsent
  cancel?: { name: string; onCancel: () => void }
}) {
  const [opened] = useState(update)
  // Null until something is filled in, so a page left open past midnight moves
  // on, but not under an update that is half written.
  const [chosenDay, setChosenDay] = useState<string | null>(update?.happened_on ?? null)
  const [stage, setStage] = useState<string>(update?.stage ?? '')
  const [note, setNote] = useState(update?.note ?? '')
  const [problem, setProblem] = useState('')
  useUnsent(note.trim() !== (opened?.note ?? ''), onUnsent)
  const problemId = useId()
  const newsId = useId()
  const today = todayHere()
  const day = chosenDay ?? today
  const saved = opened?.happened_on
  const says = { happened_on: day, stage, note: note.trim() || null }
  let news = ''
  if (gone) {
    news = GONE
  } else if (update && opened && !saysTheSame(update, opened) && !saysTheSame(update, says)) {
    news = CHANGED
  }

  function keepDay(): void {
    setChosenDay((chosen) => chosen ?? todayHere())
  }

  const submit = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault()
    const fields = event.currentTarget
    if (day === '' || (isToCome(day) && day !== saved)) {
      setProblem(day === '' ? NO_DAY : DAY_TO_COME)
      fields.querySelector('input')?.focus()
      return
    }
    if (!isStage(stage)) {
      setProblem(NO_STAGE)
      fields.querySelector('select')?.focus()
      return
    }
    setProblem('')
    const outcome = await onSave({ ...says, stage })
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
      aria-describedby={
        [news && newsId, problem && problemId].filter(Boolean).join(' ') || undefined
      }
      onKeyDown={ignoreHeldEnter}
      onSubmit={(event) => {
        void submit(event)
      }}
    >
      {news !== '' && (
        <p id={newsId} role="alert">
          {news}
        </p>
      )}
      <p>
        <label>
          Day{' '}
          <input
            type="date"
            max={saved !== undefined && saved > today ? saved : today}
            value={day}
            readOnly={held}
            onChange={(event) => {
              setChosenDay(event.target.value)
            }}
          />
        </label>
      </p>
      <ChoiceField
        label="Stage"
        options={STAGES}
        value={stage}
        held={held}
        onChange={(chosen) => {
          keepDay()
          setStage(chosen)
        }}
      />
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
              keepDay()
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

// The letters of two days compare as the days do only while both have a year of
// four digits. The field takes one of six, and any with more than four is to come.
function isToCome(day: string): boolean {
  const today = todayHere()
  return day.length > today.length || day > today
}

type Said = { happened_on: string; stage: string; note: string | null }

function saysTheSame(one: Said, other: Said): boolean {
  return (
    one.happened_on === other.happened_on && one.stage === other.stage && one.note === other.note
  )
}
