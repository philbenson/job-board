import { useId, useRef, useState } from 'react'
import {
  DOCUMENT_KIND_NAMES,
  type JobDocument,
  readJobDocuments,
} from '../../api/jobDocuments.ts'
import type { Lead } from '../../api/leads.ts'
import { copyText } from '../controls/copyText.ts'
import { Facts } from '../panel/Facts.tsx'
import { dayText } from '../wording/dayText.ts'
import { KeptBesideJob } from './KeptBesideJob.tsx'
import { useKeptBeside } from './useKeptBeside.ts'
import type { WritingBeside } from './writingBeside.ts'

/**
 * The documents that the person brought and keeps beside a job, behind a button. A job with
 * none shows nothing. `listed` is the row of the list that says whether there are any.
 */
export function LeadDocuments({
  lead,
  listed,
  under,
  beside: { onOpen },
}: {
  lead: Lead
  listed: { keeps_documents: boolean }
  /** The level of the heading of the job. */
  under: 'h3' | 'h4'
  beside: Pick<WritingBeside, 'onOpen'>
}) {
  const beside = useKeptBeside(lead.posting_id, 'documents', readJobDocuments, onOpen)
  const button = useRef<HTMLButtonElement>(null)
  if (!listed.keeps_documents) {
    return null
  }
  return (
    <KeptBesideJob
      lead={lead}
      under={under}
      what="documents"
      offer={null}
      written={false}
      beside={beside}
      button={button}
      onPress={() => {
        if (beside.open === null) {
          void beside.read()
        } else {
          beside.close()
        }
      }}
    >
      {(documents) =>
        documents.length === 0 ? (
          <p>You keep no document beside this job any more.</p>
        ) : (
          <>
            <p>
              You brought these yourself. They are apart from the brief and the tailored resume
              that this service can write about a job, and neither takes the place of one. They
              are sent to no AI model.
            </p>
            {documents.map((one) => (
              <OneDocument key={one.id} one={one} level={under === 'h3' ? 'h5' : 'h6'} />
            ))}
          </>
        )
      }
    </KeptBesideJob>
  )
}

/**
 * What it is stands beside its title, and its text apart from both, for the text to be
 * copied alone.
 *
 * Every word of it is shown as text. It may have come from a web page or from somebody else,
 * so nothing in it is ever run or made a link.
 */
function OneDocument({ one, level: Heading }: { one: JobDocument; level: 'h5' | 'h6' }) {
  const [copied, setCopied] = useState<boolean | null>(null)
  const titleId = useId()

  async function copy(): Promise<void> {
    // Taken back first: a line that says again what it says already is not heard.
    setCopied(null)
    setCopied(await copyText(one.text))
  }

  return (
    <div role="group" aria-labelledby={titleId}>
      <Heading id={titleId}>{one.title}</Heading>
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
      </p>
      <p role="status">{copied === true ? 'Copied.' : ''}</p>
      {copied === false && (
        <p role="alert">Could not copy it. Open “The text”, select it and copy that.</p>
      )}
    </div>
  )
}
