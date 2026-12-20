import { useRef } from 'react'
import type { Update, UpdateChange } from '../api/applicationUpdates.ts'
import { focusHere } from './focusHere.ts'
import { UpdateForm, type UpdateOutcome } from './UpdateForm.tsx'
import { UpdateItem } from './UpdateItem.tsx'

/**
 * What has happened since the person applied for `job`, closed at first: each
 * update, the latest first, and a form to add one.
 *
 * `onChange` sends one change and resolves to "made" once the page shows it. A
 * removed update leaves with the button that held focus: focus goes to the
 * update now in its place, or to the one before the last, or to the summary
 * once none is left.
 */
export function ApplicationUpdates({
  job,
  updates,
  held,
  onChange,
}: {
  job: string
  updates: readonly Update[]
  held: boolean
  onChange: (change: UpdateChange) => Promise<UpdateOutcome>
}) {
  const area = useRef<HTMLDetailsElement>(null)
  const summary = useRef<HTMLElement>(null)
  const list = useRef<HTMLOListElement>(null)
  const adding = `Add an update on ${job}`

  const focusAfter = (removed: number): void => {
    if (focusHere(area.current)) {
      const items = list.current?.children
      const next = items?.[removed] ?? items?.[items.length - 1]
      const place = next?.querySelector<HTMLElement>('input, button') ?? summary.current
      place?.focus()
    }
  }

  return (
    <details ref={area}>
      <summary ref={summary}>
        {updateCount(updates.length)} <span className="visually-hidden">on {job}</span>
      </summary>
      {updates.length > 0 && (
        <ol ref={list} aria-label={`Updates on ${job}`}>
          {updates.map((update, place) => (
            <UpdateItem
              key={update.id}
              job={job}
              update={update}
              held={held}
              onChange={onChange}
              onRemoved={() => {
                focusAfter(place)
              }}
            />
          ))}
        </ol>
      )}
      <UpdateForm
        name={adding}
        save="Add"
        saveName={adding}
        held={held}
        onSave={(says) => onChange({ do: 'add', says })}
      />
    </details>
  )
}

function updateCount(count: number): string {
  if (count === 0) {
    return 'No updates yet'
  }
  return count === 1 ? '1 update' : `${count} updates`
}
