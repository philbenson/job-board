import { useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { latestFirst, type Update, type UpdateChange } from '../../api/applicationUpdates.ts'
import { focusHere } from '../controls/focusHere.ts'
import type { OnUnsent } from '../controls/useUnsent.ts'
import { updateCount } from '../job/updateText.ts'
import { UpdateForm, type UpdateOutcome } from './UpdateForm.tsx'
import { type Doing, UpdateItem } from './UpdateItem.tsx'

/**
 * What has happened since the person applied for `job`, closed at first: each
 * update, the latest first, and a form to add one.
 *
 * `onChange` sends one change and resolves to "made" once the page shows it. A
 * removed update leaves with the button that held focus: focus goes to the
 * update now in its place, or, when it was the last, to the one before it, or to
 * the summary once none is left.
 *
 * Invariant: one removal is asked about at a time, so focus sent to another
 * update never lands on the button that would remove it. Several can be
 * corrected at once, since closing a form would lose what was typed in it. For
 * the same reason an update removed somewhere else keeps its place until its
 * form is closed.
 *
 * `onUnsent` hears of each form that holds a note not sent yet.
 */
export function ApplicationUpdates({
  job,
  updates,
  held,
  onChange,
  onUnsent,
}: {
  job: string
  updates: readonly Update[]
  held: boolean
  onChange: (change: UpdateChange) => Promise<UpdateOutcome>
  onUnsent: OnUnsent
}) {
  const area = useRef<HTMLDetailsElement>(null)
  const summary = useRef<HTMLElement>(null)
  const list = useRef<HTMLOListElement>(null)
  // The update whose removal is asked about.
  const [asked, setAsked] = useState<number | null>(null)
  // The updates being corrected, each as it was when its form was opened.
  const [correcting, setCorrecting] = useState<readonly Update[]>([])
  const gone = correcting.filter((opened) => !updates.some(({ id }) => id === opened.id))
  const listed = gone.length === 0 ? updates : [...updates, ...gone].sort(latestFirst)
  const adding = `Add an update on ${job}`

  const doingWith = (update: Update): Doing => {
    if (correcting.some(({ id }) => id === update.id)) {
      return 'correct'
    }
    return asked === update.id ? 'remove' : null
  }

  // On the page before this returns, for the caller to move focus.
  const setDoing = (update: Update, next: Doing): void => {
    flushSync(() => {
      setCorrecting((open) => [
        ...open.filter(({ id }) => id !== update.id),
        ...(next === 'correct' ? [update] : []),
      ])
      setAsked((before) => {
        if (next === 'remove') {
          return update.id
        }
        return before === update.id ? null : before
      })
    })
  }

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
        {updates.length === 0 ? 'No updates yet: add one' : updateCount(updates.length)}{' '}
        <span className="visually-hidden">on {job}</span>
      </summary>
      {listed.length > 0 && (
        <ol ref={list} aria-label={`Updates on ${job}`}>
          {listed.map((update, place) => (
            <UpdateItem
              key={update.id}
              job={job}
              update={update}
              gone={gone.includes(update)}
              doing={doingWith(update)}
              held={held}
              onDoing={(next) => {
                setDoing(update, next)
              }}
              onChange={onChange}
              onUnsent={onUnsent}
              onLeft={() => {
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
        onUnsent={onUnsent}
      />
    </details>
  )
}
