import { useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { Confirm } from './Confirm.tsx'
import { copyText } from './copyText.ts'
import type { Typed } from './useResumes.ts'

/**
 * What a person typed over the tailored resume for a job that no list shows, so
 * that there is no box to save it from: to read, to copy or to let go, which asks
 * first. `onLetGo` is called once they say so, and moves focus, since the buttons
 * go with it.
 */
export function TypedAdrift({
  typed: { job, text },
  onLetGo,
}: {
  typed: Typed
  onLetGo: () => void
}) {
  const [copied, setCopied] = useState<boolean | null>(null)
  const [asking, setAsking] = useState(false)
  const letGoButton = useRef<HTMLButtonElement>(null)
  const about = `what you typed over the tailored resume for ${job}`

  async function copy(): Promise<void> {
    // Taken back first: a line that says again what it says already is not heard.
    setCopied(null)
    setCopied(await copyText(text))
  }

  return (
    <div>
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
