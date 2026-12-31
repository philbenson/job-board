import { type ReactNode, useId, useState } from 'react'
import { DOCUMENT_KIND_NAMES, type JobDocument } from '../../api/jobDocuments.ts'
import { copyText } from '../controls/copyText.ts'
import { Facts } from '../panel/Facts.tsx'
import { dayText } from '../wording/dayText.ts'

/**
 * What it is stands beside its title, and its text apart from both, for the text to be
 * copied alone. `form` takes the place of all but the title while the document is changed.
 * `asking` stands in the place of the buttons that change and remove it. Those two are away
 * too while `onDo` is null, as when something is done to another document. Their names are how
 * `LeadDocuments` finds them again.
 *
 * Every word of it is shown as text. It may have come from a web page or from somebody else,
 * so nothing in it is ever run or made a link.
 */
export function OneDocument({
  one,
  level: Heading,
  form,
  asking,
  held,
  onDo,
}: {
  one: JobDocument
  level: 'h5' | 'h6'
  form: ReactNode
  asking: ReactNode
  held: boolean
  onDo: ((what: 'change' | 'remove') => void) | null
}) {
  const [copied, setCopied] = useState<boolean | null>(null)
  const titleId = useId()

  async function copy(): Promise<void> {
    // Taken back first: a line that says again what it says already is not heard.
    setCopied(null)
    setCopied(await copyText(one.text))
  }

  const doButton = (what: 'change' | 'remove', word: string) => (
    <>
      {' '}
      <button
        type="button"
        name={`${what}-${one.id}`}
        aria-disabled={held}
        aria-label={`${word} ${one.title}`}
        onClick={() => {
          if (!held) {
            onDo?.(what)
          }
        }}
      >
        {word}
      </button>
    </>
  )

  return (
    <div role="group" aria-labelledby={titleId}>
      <Heading id={titleId}>{one.title}</Heading>
      {form ?? (
        <>
          <Facts
            facts={[
              DOCUMENT_KIND_NAMES[one.kind],
              one.written_on !== null && `Written on ${dayText(one.written_on)}`,
            ]}
          />
          {one.about !== null && <p className="said">{one.about}</p>}
          <details>
            <summary>
              The text<span className="visually-hidden"> of {one.title}</span>
            </summary>
            <p className="said">{one.text}</p>
          </details>
          <p>
            <button
              type="button"
              aria-label={`Copy as text ${one.title}`}
              onClick={() => {
                void copy()
              }}
            >
              Copy as text
            </button>
            {onDo !== null && (
              <>
                {doButton('change', 'Change')}
                {doButton('remove', 'Remove')}
              </>
            )}
          </p>
          <p role="status">{copied === true ? 'Copied.' : ''}</p>
          {copied === false && (
            <p role="alert">Could not copy it. Open “The text”, select it and copy that.</p>
          )}
          {asking}
        </>
      )}
    </div>
  )
}
