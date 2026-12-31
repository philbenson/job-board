import { type RefObject, useLayoutEffect, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { Confirm } from '../controls/Confirm.tsx'
import { copyText } from '../controls/copyText.ts'
import type { Typed } from './useResumes.ts'

/**
 * What a person typed over the tailored resume for a job that no list shows, so
 * that there is no box to save it from: to read, to copy or to let go, which asks
 * first, and then calls `onLetGo`. It goes with that, or once a list shows the job
 * again. If focus is on it as it goes, focus moves to `onward`.
 */
export function UnsavedResumeText({
  typed: { job, text },
  onward,
  onLetGo,
}: {
  typed: Typed
  onward: RefObject<HTMLElement | null>
  onLetGo: () => void
}) {
  const [copied, setCopied] = useState<boolean | null>(null)
  const [asking, setAsking] = useState(false)
  const letGoButton = useRef<HTMLButtonElement>(null)
  const block = useRef<HTMLDivElement>(null)
  // Its cleanup runs before the block leaves the page, while focus is still on it.
  useLayoutEffect(() => {
    const here = block.current
    const next = onward.current
    return () => {
      if (here?.contains(document.activeElement) === true) {
        next?.focus()
      }
    }
  }, [onward])
  const about = `what you typed over the tailored resume for ${job}`

  async function copy(): Promise<void> {
    // Taken back first: a line that says again what it says already is not heard.
    setCopied(null)
    setCopied(await copyText(text))
  }

  return (
    <div ref={block}>
      <p>
        What you typed over the tailored resume for {job} is not saved. Its job is not among the
        leads and applications this page shows now, so it is kept here.
      </p>
      <details>
        <summary>What you typed</summary>
        <p className="said">{text}</p>
      </details>
      <p>
        <button
          type="button"
          aria-label={`Copy as text ${about}`}
          onClick={() => {
            void copy()
          }}
        >
          Copy as text
        </button>
        {!asking && (
          <>
            {' '}
            <button
              ref={letGoButton}
              type="button"
              aria-label={`Let it go, ${about}`}
              onClick={() => {
                setAsking(true)
              }}
            >
              Let it go
            </button>
          </>
        )}
      </p>
      <p role="status">{copied === true ? 'Copied.' : ''}</p>
      {copied === false && (
        <p role="alert">
          Could not copy it. Open “What you typed”, select the text and copy that.
        </p>
      )}
      {asking && (
        <Confirm
          question="Let go of what you typed? It is lost."
          yes="Lose what I typed"
          about={about}
          held={false}
          problem=""
          onYes={onLetGo}
          onKeep={() => {
            flushSync(() => {
              setAsking(false)
            })
            letGoButton.current?.focus()
          }}
        />
      )}
    </div>
  )
}
