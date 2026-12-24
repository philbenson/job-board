import { useId, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import type { WrittenBrief } from '../api/briefs.ts'
import type { Lead } from '../api/leads.ts'
import { type BriefPart, briefAsText, briefParts, writtenFrom } from './briefText.ts'
import { Confirm } from './Confirm.tsx'
import { focusHere } from './focusHere.ts'
import { spokenPosting } from './spokenPosting.ts'
import { timeOf } from './timeOf.ts'
import { type Briefs, type BriefsLeft, type HeldBrief, whyNotWritten } from './useBriefs.ts'
import { LOST_TOUCH } from './usePoll.ts'

const NOT_COPIED = 'Could not copy it. Select the text of the brief and copy that.'

const DOING: Record<NonNullable<HeldBrief['doing']>, string> = {
  reading: 'Loading…',
  asking: 'Asking for your brief…',
  throwing: 'Throwing your brief away…',
}
const SAID: Record<NonNullable<HeldBrief['said']>, string> = {
  written: 'Your brief is written, below.',
  'thrown-away': 'Your brief is thrown away.',
}

// The headings of a brief and of its parts, by that of the job it is under.
const LEVELS = {
  h3: { heading: 'h4', part: 'h5' },
  h4: { heading: 'h5', part: 'h6' },
} as const

/** Who is sent what for a brief, and who pays: said before the first about a job. */
const WHAT_IS_SENT =
  'It runs on your own Anthropic key, which pays for it. Anthropic is sent the posting, your profile, and the text of your resume as you checked it.'

/**
 * A button that shows the brief about a job, below the lead or the application,
 * and closes it again, which keeps focus. Whether there is one is said on the
 * button, by the brief once it has been read and before then by `listed`, which
 * is what the list says of the job. `under` is the level of the job's heading,
 * and `briefs` are those of the list.
 *
 * Every word of a brief is shown as text: a model wrote it from a posting, which
 * may have told it to put an address there.
 *
 * The status and alert lines stay while the brief is open, empty when there is
 * nothing to say, so a screen reader hears each change of their words. So does
 * the button that has one written, held while one is, and it is where focus goes
 * when the brief is thrown away. That is asked about first: it was paid for. The
 * question is of the brief shown, so when a newer one stands by then it closes.
 *
 * What came of copying has lines of its own, by its button, since another brief
 * may be on its way: the first lines go on saying so, and it is left as it is.
 */
export function LeadBrief({
  lead,
  listed,
  under,
  briefs,
}: {
  lead: Lead
  listed: boolean
  under: keyof typeof LEVELS
  briefs: Briefs
}) {
  // Whether the person is asked to say again that the brief may go.
  const [throwing, setThrowing] = useState(false)
  // What came of copying a brief last, and which: nothing is said of the next one.
  const [copied, setCopied] = useState<{ brief: number; done: boolean } | null>(null)
  const area = useRef<HTMLDivElement>(null)
  const writeButton = useRef<HTMLButtonElement>(null)
  const throwButton = useRef<HTMLButtonElement>(null)
  const againId = useId()
  const { heading: Heading, part } = LEVELS[under]
  const id = lead.posting_id
  const name = spokenPosting(lead)
  const brief = briefs.held.get(id)
  const of = brief?.of ?? null
  const written = of?.brief ?? null
  const running = of?.running === true
  const held = running || brief?.doing === 'asking' || brief?.doing === 'throwing'
  const isOpen = brief?.open === true

  let offer = 'Write a brief'
  if (isOpen) {
    offer = 'Close the brief'
  } else if (of === null ? listed : written !== null || running) {
    offer = 'Show the brief'
  }

  function openOrClose(): void {
    setCopied(null)
    if (isOpen) {
      briefs.close(id)
      setThrowing(false)
    } else {
      void briefs.open(lead)
    }
  }

  function write(): void {
    if (!held) {
      setThrowing(false)
      void briefs.write(id)
    }
  }

  async function copy(from: WrittenBrief): Promise<void> {
    // Taken back first: a line that says again what it says already is not heard.
    setCopied(null)
    let done = true
    try {
      await navigator.clipboard.writeText(briefAsText(name, from))
    } catch {
      // A browser may refuse it, or offer no clipboard to a page with no certificate.
      done = false
    }
    setCopied({ brief: from.id, done })
  }

  function askToThrowAway(): void {
    if (!held) {
      briefs.unsay(id)
      setThrowing(true)
    }
  }

  function keep(): void {
    flushSync(() => {
      briefs.unsay(id)
      setThrowing(false)
    })
    throwButton.current?.focus()
  }

  async function throwAway(shown: WrittenBrief): Promise<void> {
    if (await briefs.throwAway(id, shown)) {
      flushSync(() => {
        setThrowing(false)
      })
      if (focusHere(area.current)) {
        // The first is on the page only while there is a brief to throw away.
        const next = throwButton.current ?? writeButton.current
        next?.focus()
      }
    }
  }

  const copyEnded = copied !== null && copied.brief === written?.id ? copied.done : null
  const writes = written === null ? 'Write it now' : 'Write it again'
  const problem = brief?.problem || (held || throwing ? '' : whyNotWritten(of))
  const fromBefore =
    brief?.problem === '' && problem !== '' && written !== null
      ? ' The one below is from before.'
      : ''

  return (
    <div ref={area}>
      <p>
        <button type="button" aria-label={`${offer} about ${name}`} onClick={openOrClose}>
          {offer}
        </button>
      </p>
      {isOpen && (
        <>
          <Heading>Brief about this job</Heading>
          <p role="status">{statusOf(brief)}</p>
          <p role="alert">{throwing ? '' : problem + fromBefore}</p>
          {of !== null &&
            (written === null ? (
              <p>
                It says what the job is, where you fit and by which words of your resume or of the
                skills in your profile, where you do not and how to speak of it, what to ask, and
                what the posting leaves out. {WHAT_IS_SENT} It looks nothing up on the web.
              </p>
            ) : (
              <Written brief={written} partLevel={part} />
            ))}
          {of !== null && (
            <p>
              <button
                ref={writeButton}
                type="button"
                aria-disabled={held}
                aria-label={`${writes}, the brief about ${name}`}
                aria-describedby={written === null ? undefined : againId}
                onClick={write}
              >
                {writes}
              </button>
              {written !== null && (
                <>
                  {' '}
                  <button
                    type="button"
                    aria-label={`Copy as text the brief about ${name}`}
                    onClick={() => {
                      void copy(written)
                    }}
                  >
                    Copy as text
                  </button>
                  {!throwing && (
                    <>
                      {' '}
                      <button
                        ref={throwButton}
                        type="button"
                        aria-disabled={held}
                        aria-label={`Throw away the brief about ${name}`}
                        onClick={askToThrowAway}
                      >
                        Throw away
                      </button>
                    </>
                  )}
                </>
              )}
            </p>
          )}
          {written !== null && <p role="status">{copyEnded === true ? 'Copied.' : ''}</p>}
          {copyEnded === false && <p role="alert">{NOT_COPIED}</p>}
          {written !== null && throwing && (
            <Confirm
              question="Throw this brief away? Another counts toward the day, and your key pays for it."
              yes="Throw it away"
              about={`the brief about ${name}`}
              held={held}
              problem={problem}
              onYes={() => {
                void throwAway(written)
              }}
              onKeep={keep}
            />
          )}
          {briefs.left !== null && (
            <p>
              {written !== null && (
                <span id={againId}>
                  Writing it again replaces this one, and counts toward the {briefs.left.a_day} a
                  day.
                </span>
              )}{' '}
              {leftText(briefs.left)}
            </p>
          )}
        </>
      )}
    </div>
  )
}

function statusOf({ of, doing, lostTouch, said }: HeldBrief): string {
  if (doing !== null) {
    return DOING[doing]
  }
  if (of?.running === true) {
    return lostTouch ? LOST_TOUCH : 'Writing your brief…'
  }
  return said === null ? '' : SAID[said]
}

function leftText({ left, a_day, next_at }: BriefsLeft): string {
  return next_at === null
    ? `${left} of ${a_day} briefs left. Each comes back 24 hours after you asked for it.`
    : `You have asked for ${a_day} briefs in the last 24 hours, the most you can. You can ask for the next from ${timeOf(new Date(next_at))}.`
}

function Written({ brief, partLevel }: { brief: WrittenBrief; partLevel: 'h5' | 'h6' }) {
  return (
    <>
      <p>{writtenFrom(brief)}</p>
      {briefParts(brief).map((part) => (
        <Part key={part.heading} part={part} level={partLevel} />
      ))}
    </>
  )
}

/** A part of a brief under its heading, which names its list too. */
function Part({
  part: { heading, notes, lines },
  level: Heading,
}: {
  part: BriefPart
  level: 'h5' | 'h6'
}) {
  const headingId = useId()
  return (
    <>
      <Heading id={headingId}>{heading}</Heading>
      {notes.map((note) => (
        <p key={note}>{note}</p>
      ))}
      {lines.length > 0 && (
        <ul aria-labelledby={headingId}>
          {/* Keyed by place: a model may write one line twice. */}
          {lines.map((line, place) => (
            <li key={place}>{line}</li>
          ))}
        </ul>
      )}
    </>
  )
}
