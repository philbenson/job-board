import { useEffect, useId, useRef } from 'react'
import { focusHere } from './focusHere.ts'

/**
 * Asks before something that cannot be taken back, in place of the button that
 * would do it, with focus on "Keep it" unless the person has moved on. `about`
 * says what the question is of, for a screen reader's list of buttons. A
 * question that changes is asked again from the start when given another key.
 */
export function Confirm({
  question,
  yes,
  about,
  held,
  problem,
  onYes,
  onKeep,
}: {
  question: string
  yes: string
  about: string
  held: boolean
  problem: string
  onYes: () => void
  onKeep: () => void
}) {
  const area = useRef<HTMLDivElement>(null)
  const keepButton = useRef<HTMLButtonElement>(null)
  const questionId = useId()

  useEffect(() => {
    if (focusHere(area.current)) {
      keepButton.current?.focus()
    }
  }, [])

  return (
    <div ref={area} className="confirm">
      <p id={questionId}>{question}</p>
      <button
        type="button"
        aria-disabled={held}
        aria-label={`${yes}: ${about}`}
        aria-describedby={questionId}
        onClick={held ? undefined : onYes}
      >
        {yes}
      </button>{' '}
      <button
        ref={keepButton}
        type="button"
        aria-disabled={held}
        aria-label={`Keep it: ${about}`}
        aria-describedby={questionId}
        onClick={held ? undefined : onKeep}
      >
        Keep it
      </button>
      {problem !== '' && <p role="alert">{problem}</p>}
    </div>
  )
}
