import { type RefObject, useId, useState } from 'react'
import { flushSync } from 'react-dom'
import { MAX_RESUME_TEXT_LENGTH } from '../api/resumeText.ts'
import type { WrittenResume } from '../api/tailoredResumes.ts'
import { Confirm } from './Confirm.tsx'
import { resumeAsText } from './tailoredText.ts'
import type { Typed } from './useResumes.ts'
import { WritingBox } from './WritingBox.tsx'

/**
 * The box in which a person changes the whole text of a tailored resume.
 * `shown` is the one that stands, above it, which saving takes the place of: it
 * says so where that is not the one they began from, and that there is nowhere
 * to save to when none stands. Stopping asks first when it would lose what they
 * typed. `name` is what the resume is called, with its job.
 *
 * Its alert line is empty when there is nothing to say, so that a screen reader
 * hears each change of its words.
 */
export function ResumeEdit({
  name,
  typed,
  shown,
  held,
  problem,
  box,
  onText,
  onSave,
  onStop,
}: {
  name: string
  typed: Typed
  shown: WrittenResume | null
  held: boolean
  problem: string
  box: RefObject<HTMLTextAreaElement | null>
  onText: (text: string) => void
  onSave: () => void
  onStop: () => void
}) {
  const [asking, setAsking] = useState(false)
  const aboutId = useId()
  const isAnother = shown?.id !== typed.from.id || shown.edits !== typed.from.edits

  function stop(): void {
    if (held) {
      return
    }
    if (shown !== null && typed.text === resumeAsText(shown)) {
      onStop()
    } else {
      setAsking(true)
    }
  }

  function keep(): void {
    flushSync(() => {
      setAsking(false)
    })
    box.current?.focus()
  }

  return (
    <>
      <div id={aboutId}>
        <p>Nothing checks what you write here against your resume.</p>
        {shown === null && (
          <p>There is no tailored resume to save this to any more. Copy what you want to keep.</p>
        )}
        {shown !== null && isAnother && (
          <p>
            The one shown above is not the one you began from. Saving puts your text in the place of
            the one shown above.
          </p>
        )}
      </div>
      <div className="whole-text">
        <WritingBox
          ref={box}
          label={`The text of ${name}`}
          cap={MAX_RESUME_TEXT_LENGTH}
          rows={20}
          text={typed.text}
          onText={onText}
          held={held || shown === null}
          aboutId={aboutId}
          send="Save"
          sendName={`Save the text of ${name}`}
          onSend={onSave}
        />
      </div>
      <p role="alert">{problem}</p>
      {asking ? (
        <Confirm
          question="Stop without saving? What you typed is lost."
          yes="Lose what I typed"
          about={name}
          held={held}
          problem=""
          onYes={onStop}
          onKeep={keep}
        />
      ) : (
        <p>
          <button
            type="button"
            aria-disabled={held}
            aria-label={`Stop without saving, ${name}`}
            onClick={stop}
          >
            Stop without saving
          </button>
        </p>
      )}
    </>
  )
}
