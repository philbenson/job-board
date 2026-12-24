import { type Ref, useId } from 'react'
import { composed, lengthOf } from './profileText.ts'

/**
 * The length of what was written as the backend stores it: line breaks unified
 * to `\n`, then trimmed and composed as a profile value is. The backend stays
 * the guard, and refuses what this lets past.
 */
function storedLength(text: string): number {
  return lengthOf(composed(text.replaceAll('\r\n', '\n').replaceAll('\r', '\n')))
}

type Props = {
  label: string
  // The most code points the backend takes; it holds the same cap and refuses past it.
  cap: number
  rows: number
  text: string
  onText: (text: string) => void
  // While what was sent is out, and while what it started runs.
  held: boolean
  // The id of the words the box is about, when there are some.
  aboutId: string | null
  // The word on the button that sends it, and its whole name where the page may
  // have another such box.
  send: string
  sendName?: string
  onSend: () => void
  ref?: Ref<HTMLTextAreaElement>
}

/**
 * A box to write in, with the button that sends what was written. Enter adds a
 * line, as in the resume's text box; the button sends. The box describes itself
 * by what it is about and its count, which is in code points of the text as the
 * backend stores it. The button is held while the box shows nothing but spaces
 * or is past the cap.
 *
 * Held, the box is read-only and ignores input, and the button does nothing, so
 * focus stays where it is and what the box shows is what was sent.
 */
export function WritingBox({
  label,
  cap,
  rows,
  text,
  onText,
  held,
  aboutId,
  send,
  sendName,
  onSend,
  ref,
}: Props) {
  const boxId = useId()
  const countId = useId()
  const length = storedLength(text)
  const sendable = !held && /\S/.test(text) && length <= cap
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
            onText(event.target.value)
          }
        }}
      />
      <p id={countId}>
        {length.toLocaleString('en-US')} of {cap.toLocaleString('en-US')} characters
      </p>
      <button
        type="button"
        aria-disabled={!sendable}
        aria-label={sendName}
        onClick={() => {
          if (sendable) {
            onSend()
          }
        }}
      >
        {send}
      </button>
    </div>
  )
}
