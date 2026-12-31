import { type ReactNode, type RefObject, useId, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import type { Lead } from '../../api/leads.ts'
import type { WritingStanding } from '../../api/writings.ts'
import { Confirm } from '../controls/Confirm.tsx'
import { copyText } from '../controls/copyText.ts'
import { focusHere } from '../controls/focusHere.ts'
import { spokenPosting } from '../job/spokenPosting.ts'
import { LeftToday } from '../panel/LeftToday.tsx'
import { sentOnYourKey } from '../wording/providerWords.ts'
import {
  type Held,
  type Said,
  type Writings,
  isHeld,
  whyNotWritten,
} from './useWritings.ts'

// The headings of what was written and of its parts, by that of the job it is under.
const LEVELS = {
  h3: { heading: 'h4', part: 'h5' },
  h4: { heading: 'h5', part: 'h6' },
} as const

/** The level of the heading of the job that something written is under. */
export type Under = keyof typeof LEVELS

export type PartLevel = (typeof LEVELS)[Under]['part']

/** What one kind says for itself, besides what its noun does. */
export type Words = {
  /** On the button that opens it while there is none, as "Write a brief". */
  offer: string
  /** Between what one is called and its job's name: "about" or "for". */
  of: string
  heading: string
  /** What one is, said before the first. */
  is: string
  /** What the provider is sent, to end a sentence that names it. */
  sends: string
}

/** What is asked before one that was paid for, or changed by hand, is lost. */
type Asking = 'throwing' | 'replacing' | null

const doingText = (doing: NonNullable<Held<WritingStanding>['doing']>, noun: string): string =>
  ({
    reading: 'Loading…',
    asking: `Asking for your ${noun}…`,
    saving: 'Saving…',
    throwing: `Throwing your ${noun} away…`,
  })[doing]

const saidText = (said: Said, noun: string): string =>
  ({
    written: `Your ${noun} is written, below.`,
    'thrown-away': `Your ${noun} is thrown away.`,
    saved: 'Your changes are saved.',
    'put-back': 'What was written is back in its place.',
  })[said]

/**
 * A button that shows what is written about a job, below the lead or the application,
 * and closes it again, which keeps focus. The button says whether there is one, by the
 * one itself once it has been read and before then by `listed`, which is what the list
 * says of the job.
 *
 * Every word of it is shown as text: a model wrote it from a posting, which may have
 * told it to put an address there.
 *
 * The status and alert lines stay while it is open, for the reason `StatusLine` gives.
 * The button that asks for one to be written stays too, held while one is being
 * written. A held control has `aria-disabled`, since `disabled` would drop keyboard
 * focus. That stops no press, so its handler must do nothing too. When what was written
 * is thrown away focus goes to the heading, and not to that button: Enter pressed again
 * would have another written, which is paid for.
 *
 * Throwing away is asked about first. So is writing it again where `losesTheirs` says
 * the person changed it, in the place of that button, and both questions then say that
 * the changes go too. Each question is about the one shown. When a newer one stands by
 * the time Yes is pressed, that one is kept and shown, and the question closes.
 *
 * What came of copying has lines of its own, by its button, since another may be on its
 * way: the first lines go on saying so.
 *
 * `change` is the box in which the person changes it, while they do. It stands where
 * the buttons would, and says for itself what came of saving. `onward` is given the
 * heading, for focus to go to from there.
 */
export function LeadWriting<Of extends WritingStanding, Written extends { id: number }>({
  lead,
  listed,
  under,
  writings,
  words,
  body,
  asText,
  losesTheirs = () => false,
  change = null,
  onward,
}: {
  lead: Lead
  listed: boolean
  under: Under
  writings: Writings<Of, Written>
  words: Words
  body: (written: Written, partLevel: PartLevel) => ReactNode
  asText: (written: Written, job: string) => string
  losesTheirs?: (written: Written) => boolean
  change?: ReactNode
  onward?: RefObject<HTMLHeadingElement | null>
}) {
  const [asking, setAsking] = useState<Asking>(null)
  // What came of the last copy, with the number and the text of what was copied. Once
  // the page shows another, or the text reads differently, nothing is said of it.
  const [copied, setCopied] = useState<{ id: number; text: string; done: boolean } | null>(null)
  const area = useRef<HTMLDivElement>(null)
  const ownHeading = useRef<HTMLHeadingElement>(null)
  const heading = onward ?? ownHeading
  const writeButton = useRef<HTMLButtonElement>(null)
  const throwButton = useRef<HTMLButtonElement>(null)
  const againId = useId()
  const { heading: Heading, part } = LEVELS[under]
  const { noun } = writings.kind
  const id = lead.posting_id
  const name = spokenPosting(lead)
  const named = `the ${noun} ${words.of} ${name}`
  const one = writings.held.get(id)
  const of = one?.of ?? null
  const written = of === null ? null : writings.kind.writtenIn(of)
  const running = of?.running === true
  const held = isHeld(one)
  const isOpen = one?.open === true
  if (change !== null && asking !== null) {
    // The person began to change the text and left the question unanswered. It closes,
    // or it would be back on the page once they stop.
    setAsking(null)
  }

  let offer = words.offer
  if (isOpen) {
    offer = `Close the ${noun}`
  } else if (of === null ? listed : written !== null || running) {
    offer = `Show the ${noun}`
  }

  function openOrClose(): void {
    setCopied(null)
    if (isOpen) {
      writings.close(id)
      setAsking(null)
    } else {
      void writings.open(lead)
    }
  }

  function askTo(ask: Asking): void {
    if (!held) {
      writings.unsay(id)
      setAsking(ask)
    }
  }

  function write(): void {
    if (held) {
      return
    }
    if (written !== null && losesTheirs(written)) {
      askTo('replacing')
    } else {
      setAsking(null)
      void writings.write(id)
    }
  }

  async function copy(from: Written): Promise<void> {
    // Taken back first: a line that says again what it says already is not heard.
    setCopied(null)
    const text = asText(from, name)
    setCopied({ id: from.id, text, done: await copyText(text) })
  }

  function keep(): void {
    const asked = asking === 'throwing' ? throwButton : writeButton
    flushSync(() => {
      writings.unsay(id)
      setAsking(null)
    })
    asked.current?.focus()
  }

  function replace(): void {
    flushSync(() => {
      setAsking(null)
    })
    writeButton.current?.focus()
    void writings.write(id)
  }

  async function throwAway(shown: Written): Promise<void> {
    if (await writings.throwAway(id, shown)) {
      flushSync(() => {
        setAsking(null)
      })
      if (focusHere(area.current)) {
        heading.current?.focus()
      }
    }
  }

  const copyEnded =
    written !== null && copied?.id === written.id && copied.text === asText(written, name)
      ? copied.done
      : null
  const writes = written === null ? 'Write it now' : 'Write it again'
  const askedAbout = asking !== null || change !== null
  const problem = one?.problem || (held || askedAbout ? '' : whyNotWritten(of, noun, writings.provider))
  const fromBefore =
    one?.problem === '' && problem !== '' && written !== null
      ? ' The one below is from before.'
      : ''

  return (
    <div ref={area}>
      <p>
        <button type="button" aria-label={`${offer} ${words.of} ${name}`} onClick={openOrClose}>
          {offer}
        </button>
      </p>
      {isOpen && (
        <>
          <Heading ref={heading} tabIndex={-1}>
            {words.heading}
          </Heading>
          <p role="status">{statusOf(one, noun)}</p>
          <p role="alert">{askedAbout ? '' : problem + fromBefore}</p>
          {written !== null && body(written, part)}
          {of !== null && written === null && change === null && (
            <p>
              {words.is} {sentOnYourKey(writings.provider)} {words.sends}
            </p>
          )}
          {change}
          {of !== null && change === null && (
            <p>
              {asking !== 'replacing' && (
                <button
                  ref={writeButton}
                  type="button"
                  aria-disabled={held}
                  aria-label={`${writes}, ${named}`}
                  aria-describedby={written === null ? undefined : againId}
                  onClick={write}
                >
                  {writes}
                </button>
              )}
              {written !== null && (
                <>
                  {' '}
                  <button
                    type="button"
                    aria-label={`Copy as text ${named}`}
                    onClick={() => {
                      void copy(written)
                    }}
                  >
                    Copy as text
                  </button>
                  {asking !== 'throwing' && (
                    <>
                      {' '}
                      <button
                        ref={throwButton}
                        type="button"
                        aria-disabled={held}
                        aria-label={`Throw away ${named}`}
                        onClick={() => {
                          askTo('throwing')
                        }}
                      >
                        Throw away
                      </button>
                    </>
                  )}
                </>
              )}
            </p>
          )}
          {written !== null && change === null && (
            <>
              <p role="status">{copyEnded === true ? 'Copied.' : ''}</p>
              {copyEnded === false && (
                <p role="alert">{`Could not copy it. Select the text of the ${noun} and copy that.`}</p>
              )}
              {asking === 'throwing' && (
                <Confirm
                  question={[
                    `Throw this ${noun} away?`,
                    ...(losesTheirs(written) ? ['Your own changes go with it.'] : []),
                    'Another counts toward the day, and your key pays for it.',
                  ].join(' ')}
                  yes="Throw it away"
                  about={named}
                  held={held}
                  problem={problem}
                  onYes={() => {
                    void throwAway(written)
                  }}
                  onKeep={keep}
                />
              )}
              {asking === 'replacing' && (
                <Confirm
                  question={`Write this ${noun} again? The next one takes its place, and your own changes go with it.`}
                  yes="Write it again"
                  about={named}
                  held={held}
                  problem={problem}
                  onYes={replace}
                  onKeep={keep}
                />
              )}
            </>
          )}
          {writings.left !== null && change === null && (
            <p>
              {written !== null && (
                <span id={againId}>
                  Writing it again replaces this one, and counts toward the {writings.left.a_day} a
                  day. {sentOnYourKey(writings.provider)} {words.sends}
                </span>
              )}{' '}
              <LeftToday left={writings.left} many={`${noun}s`} ask="ask for" />
            </p>
          )}
        </>
      )}
    </div>
  )
}

function statusOf({ of, doing, lostTouch, said }: Held<WritingStanding>, noun: string): string {
  if (doing !== null) {
    return doingText(doing, noun)
  }
  if (of?.running === true) {
    return lostTouch || `Writing your ${noun}…`
  }
  return said === null ? '' : saidText(said, noun)
}

export function WrittenPart({
  heading,
  level: Heading,
  notes = [],
  lines,
}: {
  heading: string
  level: PartLevel
  notes?: string[]
  lines: ReactNode[]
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
