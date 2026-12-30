import { type FormEvent, useId, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import type { Lead } from '../../api/leads.ts'
import { type Mark, type MarkKind, type MarkToMake } from '../../api/marks.ts'
import { MAX_REASON_LENGTH } from '../../api/serviceLimits.ts'
import { focusHere } from '../controls/focusHere.ts'
import { ignoreHeldEnter } from '../controls/ignoreHeldEnter.ts'
import { type OnUnsent, useUnsent } from '../controls/useUnsent.ts'
import { AskAboutButton } from '../job/AskAboutButton.tsx'
import { jobHeading } from '../job/jobHeading.ts'
import { spokenPosting } from '../job/spokenPosting.ts'

const MARKED: Record<MarkKind, string> = {
  applied: 'You applied to this job. It leaves this list when the list next loads.',
  passed: 'You passed on this job. It leaves this list when the list next loads.',
}
const UNDOING: Record<MarkKind, string> = { applied: 'applying to', passed: 'passing on' }

/**
 * How the lead is shown after a mark: as it was asked for; marked, but not so,
 * by a mark made elsewhere; or not marked.
 */
export type MarkShown = 'as-asked' | 'otherwise' | 'unmarked'

/**
 * What a person can do about a lead: say they applied, pass on it with or
 * without a reason, or take either back; or star it, so that it comes first,
 * until they press the star again. While it is not marked they can also ask
 * about it, which only `onAsk` hears of: one they applied to has the button in
 * the list of those. A lead marked or starred stays where it is, so nothing on
 * a long list moves under the person.
 *
 * `problem` is why the last change was not made, as far as is known. It marks the
 * reason typed as wrong only when that is `unfit`: a mark with no answer, or one
 * refused for a lead that has gone, says nothing of it.
 *
 * `onMark` resolves to how the lead is now marked, and `onUndo` to whether it no
 * longer is, once the page shows it. A reason typed is let go only once a pass
 * was saved with it. The button that asked for either has then left the page, so
 * focus goes to the line that says how the lead is marked, or to the lead's
 * title once it no longer is, unless the person has moved on. Neither is a
 * button, so that Enter pressed again takes nothing back. The star's button
 * stays, pressed or not, and focus with it.
 * `onUnsent` hears of a reason typed and not sent yet.
 * While any change runs the buttons are held with aria-disabled, which keeps
 * focus where it is, and the panel that sends the changes does nothing.
 */
export function LeadActions({
  lead,
  mark,
  starred,
  held,
  problem,
  unfit,
  onMark,
  onUndo,
  onStar,
  onUnsent,
  onAsk,
}: {
  lead: Lead
  mark: Mark | undefined
  starred: boolean
  held: boolean
  problem: string
  unfit: boolean
  onMark: (toMake: MarkToMake) => Promise<MarkShown>
  onUndo: (mark: Mark) => Promise<boolean>
  onStar: (starred: boolean) => void
  onUnsent: OnUnsent
  onAsk: (() => void) | undefined
}) {
  const [passing, setPassing] = useState(false)
  const [reason, setReason] = useState('')
  useUnsent(passing && reason.trim() !== '', onUnsent)
  const area = useRef<HTMLDivElement>(null)
  const markedLine = useRef<HTMLParagraphElement>(null)
  const reasonInput = useRef<HTMLInputElement>(null)
  const passButton = useRef<HTMLButtonElement>(null)
  const noteId = useId()
  const problemId = useId()
  const name = spokenPosting(lead)

  function focusMarked(): void {
    if (focusHere(area.current)) {
      markedLine.current?.focus()
    }
  }

  const apply = async (): Promise<void> => {
    if ((await onMark({ kind: 'applied' })) !== 'unmarked') {
      focusMarked()
    }
  }

  const pass = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault()
    const marked = await onMark({ kind: 'passed', reason: reason.trim() || null })
    if (marked === 'unmarked') {
      return
    }
    flushSync(() => {
      setPassing(false)
      if (marked === 'as-asked') {
        setReason('')
      }
    })
    focusMarked()
  }

  const undo = async (made: Mark): Promise<void> => {
    if ((await onUndo(made)) && focusHere(area.current)) {
      jobHeading(area.current?.closest('li'))?.focus()
    }
  }

  const startPassing = (): void => {
    flushSync(() => {
      setPassing(true)
    })
    reasonInput.current?.focus()
  }

  const stopPassing = (): void => {
    flushSync(() => {
      setPassing(false)
    })
    passButton.current?.focus()
  }

  const controls = () => {
    if (mark !== undefined) {
      return (
        <p ref={markedLine} tabIndex={-1}>
          {MARKED[mark.kind]}{' '}
          <button
            type="button"
            aria-disabled={held}
            aria-label={`Undo ${UNDOING[mark.kind]} ${name}`}
            onClick={() => {
              void undo(mark)
            }}
          >
            Undo
          </button>
        </p>
      )
    }
    if (passing) {
      return (
        <form
          noValidate
          onKeyDown={ignoreHeldEnter}
          onSubmit={(event) => {
            void pass(event)
          }}
        >
          <label>
            Why pass? (optional){' '}
            <input
              ref={reasonInput}
              type="text"
              name="reason"
              autoComplete="off"
              maxLength={MAX_REASON_LENGTH}
              value={reason}
              readOnly={held}
              aria-invalid={problem !== '' && unfit}
              aria-describedby={problem === '' ? noteId : `${problemId} ${noteId}`}
              onChange={(event) => {
                setReason(event.target.value)
              }}
            />
          </label>{' '}
          <button type="submit" aria-disabled={held} aria-label={`Pass on ${name}`}>
            Pass
          </button>{' '}
          <button
            type="button"
            aria-disabled={held}
            aria-label={`Cancel passing on ${name}`}
            onClick={held ? undefined : stopPassing}
          >
            Cancel
          </button>
          <p id={noteId}>
            It changes no score. The interviewer reads your latest reasons when your next
            interview starts.
          </p>
        </form>
      )
    }
    return (
      <p>
        <button
          type="button"
          aria-disabled={held}
          aria-label={`I applied to ${name}`}
          onClick={() => {
            void apply()
          }}
        >
          I applied
        </button>{' '}
        <button
          ref={passButton}
          type="button"
          aria-disabled={held}
          aria-label={`Pass on ${name}`}
          onClick={held ? undefined : startPassing}
        >
          Pass
        </button>{' '}
        <button
          type="button"
          aria-pressed={starred}
          aria-disabled={held}
          aria-label={`Star ${name}`}
          onClick={() => {
            onStar(!starred)
          }}
        >
          <span aria-hidden="true">{starred ? '★' : '☆'}</span> Star
        </button>
        {onAsk !== undefined && (
          <>
            {' '}
            <AskAboutButton posting={lead} onAsk={onAsk} />
          </>
        )}
      </p>
    )
  }

  return (
    <div ref={area}>
      {controls()}
      {problem !== '' && (
        <p id={problemId} role="alert">
          {problem}
        </p>
      )}
    </div>
  )
}
