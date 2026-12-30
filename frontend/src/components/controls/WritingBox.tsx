import { type Ref, useId, useState } from 'react'
import { lengthOf } from '../wording/textAndNumbers.ts'
import { asStored } from './storedText.ts'
import { whyNothingHappens } from './whyNothingHappens.ts'

type Props = {
  label: string
  // In code points. The backend holds the same cap and refuses past it.
  cap: number
  rows: number
  text: string
  // The text as the backend stores it, which is what it counts.
  stored?: (text: string) => string
  onText: (text: string) => void
  // While what was sent is out, and while what it started runs.
  held: boolean
  // The id of the words the box is about.
  aboutId: string | null
  // The word on the button, and its whole name where the page may have another such
  // box.
  send: string
  sendName?: string
  // For the words that say why a press did nothing.
  does?: 'save' | 'send'
  onSend: () => void
  ref?: Ref<HTMLTextAreaElement>
}

/**
 * A box to write in, with the button that sends what was written. Enter adds a line.
 * The box describes itself by what it is about and its count. While it shows nothing or
 * is past the cap, the button sends nothing, and a press on it says why until the text
 * changes. The backend stays the guard, and refuses what this lets past.
 *
 * Held, the box is read-only and ignores input, and the button does nothing, so focus
 * stays where it is and what the box shows is what was sent.
 */
export function WritingBox({
  label,
  cap,
  rows,
  text,
  stored = asStored,
  onText,
  held,
  aboutId,
  send,
  sendName,
  does = 'send',
  onSend,
  ref,
}: Props) {
  const boxId = useId()
  const countId = useId()
  const length = lengthOf(stored(text))
  const problem = whyNothingHappens(does, length, cap)
  const [pressed, setPressed] = useState(false)
  return (
    <div>
      <label htmlFor={boxId}>{label}</label>
      <textarea
        ref={ref}
        id={boxId}
        value={text}
        rows={rows}
        aria-describedby={aboutId === null ? countId : `${aboutId} ${countId}`}
        readOnly={held}
        aria-disabled={held}
        onChange={(event) => {
          if (!held) {
            setPressed(false)
            onText(event.target.value)
          }
        }}
      />
      <p id={countId}>
        {length.toLocaleString('en-US')} of {cap.toLocaleString('en-US')} characters
      </p>
      <button
        type="button"
        aria-disabled={held || problem !== ''}
        aria-label={sendName}
        onClick={() => {
          if (held) {
            return
          }
          setPressed(problem !== '')
          if (problem === '') {
            onSend()
          }
        }}
      >
        {send}
      </button>
      {pressed && problem !== '' && <p role="alert">{problem}</p>}
    </div>
  )
}
