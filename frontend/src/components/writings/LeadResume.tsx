import { type ReactNode, useEffect, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import type { Lead } from '../../api/leads.ts'
import type { WrittenResume } from '../../api/tailoredResumes.ts'
import { Confirm } from '../controls/Confirm.tsx'
import { focusHere } from '../controls/focusHere.ts'
import { resumeAsStored } from '../controls/storedText.ts'
import { spokenPosting } from '../job/spokenPosting.ts'
import { LeadWriting, type PartLevel, type Under, type Words } from './LeadWriting.tsx'
import { ResumeEdit } from './ResumeEdit.tsx'
import { TailoredLines } from './TailoredLines.tsx'
import { resumeAsText, writtenFromResume } from './tailoredText.ts'
import type { Resumes } from './useResumes.ts'
import { isHeld } from './useWritings.ts'

const WORDS: Words = {
  offer: 'Tailor my resume',
  of: 'for',
  heading: 'Your resume, tailored for this job',
  is: 'A model puts what matters for this job first, leaves out what does not, and rewords lines. It is told to add nothing, and each line is checked against the lines of your resume that it came from.',
  sends: 'the posting and the text of your resume as you checked it.',
}

/**
 * The person's resume tailored for a job, which they can change.
 *
 * Once they have, their own text stands and what was written is kept behind it, to be
 * opened or gone back to. Going back is asked about first, since their text goes for
 * good. While they change it, or are asked, no other button that would change it is on
 * the page.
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
  const heading = useRef<HTMLHeadingElement>(null)
  const id = lead.posting_id
  const name = `the ${resumes.kind.noun} ${WORDS.of} ${spokenPosting(lead)}`
  const one = resumes.held.get(id)
  const written = one?.of?.resume ?? null
  const held = isHeld(one)
  const typed = resumes.typed.get(id)
  const isTheirs = written !== null && written.edited !== null
  if (asksToGoBack && (one?.open !== true || !isTheirs)) {
    // The question closes by itself in two cases. The person closed the resume, and
    // opening it again must not ask. Or their own text has gone, because they went back
    // to what was written, here or in another tab.
    setAsksToGoBack(false)
  }
  const asked = useRef(false)
  useEffect(() => {
    // The button that had focus has left the page with the question. Focus is not lost
    // when the person closed the resume or pressed Keep it: it is then on a button that
    // stays.
    if (asked.current && !asksToGoBack && focusHere(null)) {
      const next = changeButton.current ?? heading.current
      next?.focus()
    }
    asked.current = asksToGoBack
  }, [asksToGoBack])

  function begin(from: WrittenResume): void {
    if (held) {
      return
    }
    flushSync(() => {
      resumes.unsay(id)
      const text = resumeAsText(from)
      resumes.type(id, { job: spokenPosting(lead), text, from: { id: from.id, edits: from.edits, text } })
    })
    box.current?.focus()
  }

  /**
   * Puts focus where the box was opened from, now that it has gone, or on the heading
   * when there is no resume left to change.
   */
  function moveOn(change: () => void): void {
    flushSync(change)
    if (focusHere(area.current)) {
      const next = changeButton.current ?? heading.current
      next?.focus()
    }
  }

  function letGo(text: string): void {
    moveOn(() => {
      resumes.unsay(id)
      resumes.letGo(id, text)
    })
  }

  /**
   * Saves what they typed in the place of the one shown. That very text again is
   * no change of theirs, and what the model wrote is not their own text. It is
   * sent all the same while an earlier save may have been made, since what stands
   * may then be another than the one shown.
   */
  async function save(shown: WrittenResume, text: string): Promise<void> {
    const kept = resumeAsStored(text)
    if (kept === resumeAsStored(resumeAsText(shown)) && one?.unsure !== true) {
      letGo(text)
    } else if (await resumes.save(id, shown, kept === resumeAsStored(shown.text) ? null : text)) {
      moveOn(() => {
        resumes.letGo(id, text)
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
  // The box is also shown when the service refused to read the resume: what the person
  // typed must stay in sight, for them to copy.
  if (one && (one.of !== null || one.refused) && typed !== undefined) {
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
          if (written !== null) {
            void save(written, typed.text)
          }
        }}
        onStop={() => {
          letGo(typed.text)
        }}
      />
    )
  } else if (asksToGoBack && one && isTheirs) {
    change = (
      <Confirm
        question="Go back to what was written? Your own changes are lost."
        yes="Go back to it"
        about={name}
        held={held}
        problem={one.problem}
        onYes={() => {
          void resumes.save(id, written, null)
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
        onward={heading}
      />
    </div>
  )
}
