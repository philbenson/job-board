import { useRef, useState } from 'react'
import type { Update, UpdateChange } from '../../api/applicationUpdates.ts'
import { Confirm } from '../controls/Confirm.tsx'
import { focusHere } from '../controls/focusHere.ts'
import type { OnUnsent } from '../controls/useUnsent.ts'
import { updateText } from '../job/updateText.ts'
import { UpdateForm, type UpdateOutcome } from './UpdateForm.tsx'

/** What the person is doing with an update: the list holds it, through `onDoing`. */
export type Doing = 'correct' | 'remove' | null

/**
 * One update, with a way to correct it, in the form that takes its place, and
 * to remove it, which is asked about first. One that is `gone` was removed
 * somewhere else and is here for its form alone. Focus goes to what takes the
 * place of a control that leaves; once the update has left the list it is the
 * list's to place, through `onLeft`.
 */
export function UpdateItem({
  job,
  update,
  gone,
  doing,
  held,
  onDoing,
  onChange,
  onUnsent,
  onLeft,
}: {
  job: string
  update: Update
  gone: boolean
  doing: Doing
  held: boolean
  onDoing: (next: Doing) => void
  onChange: (change: UpdateChange) => Promise<UpdateOutcome>
  onUnsent: OnUnsent
  onLeft: () => void
}) {
  const [problem, setProblem] = useState('')
  const item = useRef<HTMLLIElement>(null)
  const correctButton = useRef<HTMLButtonElement>(null)
  const removeButton = useRef<HTMLButtonElement>(null)
  const text = updateText(update)
  const name = `${text} for ${job}`

  const correct = (): void => {
    onDoing('correct')
    item.current?.querySelector('input')?.focus()
  }

  const remove = async (): Promise<void> => {
    setProblem('')
    const outcome = await onChange({ do: 'remove', id: update.id })
    if (outcome === 'made') {
      onLeft()
    } else if (outcome !== null) {
      setProblem(outcome.problem)
    }
  }

  if (doing === 'correct') {
    return (
      <li ref={item}>
        <UpdateForm
          name={`Correct ${name}`}
          update={update}
          gone={gone}
          save="Save"
          saveName={`Save ${name}`}
          held={held}
          onUnsent={onUnsent}
          onSave={async (says) => {
            const outcome = await onChange({ do: 'correct', id: update.id, says })
            if (outcome === 'made') {
              onDoing(null)
              if (focusHere(item.current)) {
                correctButton.current?.focus()
              }
            }
            return outcome
          }}
          cancel={{
            name: `Cancel correcting ${name}`,
            onCancel: () => {
              onDoing(null)
              if (gone) {
                onLeft()
              } else {
                correctButton.current?.focus()
              }
            },
          }}
        />
      </li>
    )
  }
  return (
    <li ref={item}>
      <p>{text}</p>
      {update.note !== null && <p>{update.note}</p>}
      {doing === 'remove' ? (
        <Confirm
          question="Remove this update?"
          yes="Remove it"
          about={name}
          held={held}
          problem={problem}
          onYes={() => {
            void remove()
          }}
          onKeep={() => {
            onDoing(null)
            removeButton.current?.focus()
          }}
        />
      ) : (
        <p>
          <button
            ref={correctButton}
            type="button"
            aria-disabled={held}
            aria-label={`Correct ${name}`}
            onClick={held ? undefined : correct}
          >
            Correct
          </button>{' '}
          <button
            ref={removeButton}
            type="button"
            aria-disabled={held}
            aria-label={`Remove ${name}`}
            onClick={() => {
              if (!held) {
                setProblem('')
                onDoing('remove')
              }
            }}
          >
            Remove
          </button>
        </p>
      )}
    </li>
  )
}
