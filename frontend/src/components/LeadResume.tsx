import { type ReactNode, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import type { Lead } from '../api/leads.ts'
import type { WrittenResume } from '../api/tailoredResumes.ts'
import { Confirm } from './Confirm.tsx'
import { focusHere } from './focusHere.ts'
import { LeadWriting, type PartLevel, type Under, type Words } from './LeadWriting.tsx'
import { ResumeEdit } from './ResumeEdit.tsx'
import { spokenPosting } from './spokenPosting.ts'
import { TailoredLines } from './TailoredLines.tsx'
import { resumeAsText, writtenFromResume } from './tailoredText.ts'
import type { Resumes } from './useResumes.ts'
import { isHeld } from './useWritings.ts'

const WORDS: Words = {
  offer: 'Tailor my resume',
  of: 'for',
  heading: 'Your resume, tailored for this job',
  before:
    'A model puts what matters for this job first, leaves out what does not, and rewords lines. It is told to add nothing, and each line is checked against the lines of your resume that it came from. It runs on your own Anthropic key, which pays for it. Anthropic is sent the posting and the text of your resume as you checked it.',
}

/**
 * The person's resume tailored for a job, which `LeadWriting` shows as it does
 * anything written about one, and which they can change.
 *
 * Once they have, their own text stands and what was written is kept behind it,
 * to be opened or gone back to. Going back is asked about first, since their
 * text goes for good. While they change it, or are asked, no other button that
 * would change it is on the page.
 */
export function LeadResume({
  lead,
  listed,
  under,
  resumes,
}: {
  lead: Lead
  listed: boolean
  under: Under
  resumes: Resumes
}) {
  const [asksToGoBack, setAsksToGoBack] = useState(false)
  const area = useRef<HTMLDivElement>(null)
  const box = useRef<HTMLTextAreaElement>(null)
  const changeButton = useRef<HTMLButtonElement>(null)
  const backButton = useRef<HTMLButtonElement>(null)
  const writeButton = useRef<HTMLButtonElement>(null)
  const id = lead.posting_id
  const name = `the ${resumes.kind.noun} ${WORDS.of} ${spokenPosting(lead)}`
  const one = resumes.held.get(id)
  const written = one?.of?.resume ?? null
  const held = isHeld(one)
  const typed = resumes.typed.get(id)
  if (asksToGoBack && one?.open !== true) {
    // Closed with the question open, which opening it again is no answer to.
    setAsksToGoBack(false)
  }

  function begin(from: WrittenResume): void {
    if (held) {
      return
    }
    flushSync(() => {
      resumes.unsay(id)
      resumes.type(id, { text: resumeAsText(from), from: { id: from.id, edits: from.edits } })
    })
    box.current?.focus()
  }

  /** Puts focus where the box or the question was opened from, now that it has gone. */
  function moveOn(change: () => void): void {
    flushSync(change)
    if (focusHere(area.current)) {
      const next = changeButton.current ?? writeButton.current
      next?.focus()
    }
  }

  async function save(shown: WrittenResume | null, text: string | null): Promise<void> {
    if (shown !== null && (await resumes.save(id, shown, text))) {
      moveOn(() => {
        setAsksToGoBack(false)
        if (text !== null) {
          resumes.letGo(id, text)
        }
      })
    }
  }

  function askToGoBack(): void {
    if (!held) {
      resumes.unsay(id)
      setAsksToGoBack(true)
    }
  }

  let change: ReactNode = null
  if (one?.of && typed !== undefined) {
    change = (
      <ResumeEdit
        name={name}
        typed={typed}
        shown={written}
        held={held}
        problem={one.problem}
        box={box}
        onText={(text) => {
          resumes.type(id, { ...typed, text })
        }}
        onSave={() => {
          void save(written, typed.text)
        }}
        onStop={() => {
          moveOn(() => {
            resumes.unsay(id)
            resumes.letGo(id, typed.text)
          })
        }}
      />
    )
  } else if (asksToGoBack && one && written !== null && written.edited !== null) {
    change = (
      <Confirm
        question="Go back to what was written? Your own changes are lost."
        yes="Go back to it"
        about={name}
        held={held}
        problem={one.problem}
        onYes={() => {
          void save(written, null)
        }}
        onKeep={() => {
          flushSync(() => {
            resumes.unsay(id)
            setAsksToGoBack(false)
          })
          backButton.current?.focus()
        }}
      />
    )
  }

  function body(resume: WrittenResume, level: PartLevel): ReactNode {
    return (
      <>
        <p>{writtenFromResume(resume)}</p>
        {resume.edited === null ? (
          <TailoredLines resume={resume} level={level} />
        ) : (
          <>
            <p>This is your own text. Nothing checks it against your resume.</p>
            <p className="said">{resume.edited}</p>
            <details>
              <summary>What was written, line by line</summary>
              <TailoredLines resume={resume} level={level} />
            </details>
          </>
        )}
        {change === null && (
          <p>
            <button
              ref={changeButton}
              type="button"
              aria-disabled={held}
              aria-label={`Change the text of ${name}`}
              onClick={() => {
                begin(resume)
              }}
            >
              Change the text
            </button>
            {resume.edited !== null && (
              <>
                {' '}
                <button
                  ref={backButton}
                  type="button"
                  aria-disabled={held}
                  aria-label={`Go back to what was written, ${name}`}
                  onClick={askToGoBack}
                >
                  Go back to what was written
                </button>
              </>
            )}
          </p>
        )}
      </>
    )
  }

  return (
    <div ref={area}>
      <LeadWriting
        lead={lead}
        listed={listed}
        under={under}
        writings={resumes}
        words={WORDS}
        body={body}
        asText={resumeAsText}
        losesTheirs={({ edited }) => edited !== null}
        change={change}
        onward={writeButton}
      />
    </div>
  )
}
