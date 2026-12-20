import { useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import type { Update, UpdateChange } from '../api/applicationUpdates.ts'
import { Confirm } from './Confirm.tsx'
import { focusHere } from './focusHere.ts'
import { UpdateForm, type UpdateOutcome } from './UpdateForm.tsx'
import { updateText } from './updateText.ts'

/**
 * One update, with a way to correct it, in the form that takes its place, and
 * to remove it, which is asked about first. Focus goes to what takes the place
 * of a control that leaves; once the update is removed it is the list's to
 * place, through `onRemoved`.
 */
export function UpdateItem({
  job,
  update,
  held,
  onChange,
  onRemoved,
}: {
  job: string
  update: Update
  held: boolean
  onChange: (change: UpdateChange) => Promise<UpdateOutcome>
  onRemoved: () => void
}) {
  const [doing, setDoing] = useState<'correct' | 'remove' | null>(null)
  const [problem, setProblem] = useState('')
  const item = useRef<HTMLLIElement>(null)
  const correctButton = useRef<HTMLButtonElement>(null)
  const removeButton = useRef<HTMLButtonElement>(null)
  const text = updateText(update)
  const name = `${text} for ${job}`

  const show = (next: 'correct' | null): void => {
    flushSync(() => {
      setDoing(next)
    })
  }

  const correct = (): void => {
    show('correct')
    item.current?.querySelector('input')?.focus()
  }

  const remove = async (): Promise<void> => {
    setProblem('')
    const outcome = await onChange({ do: 'remove', id: update.id })
    if (outcome === 'made') {
      onRemoved()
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
          save="Save"
          saveName={`Save ${name}`}
          held={held}
          onSave={async (says) => {
            const outcome = await onChange({ do: 'correct', id: update.id, says })
            if (outcome === 'made') {
              show(null)
              if (focusHere(item.current)) {
                correctButton.current?.focus()
              }
            }
            return outcome
          }}
          cancel={{
            name: `Cancel correcting ${name}`,
            onCancel: () => {
              show(null)
              correctButton.current?.focus()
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
            show(null)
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
                setDoing('remove')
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
