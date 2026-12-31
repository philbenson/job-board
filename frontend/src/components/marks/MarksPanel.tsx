import { useCallback, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { type UpdateChange, updatesAfter } from '../../api/applicationUpdates.ts'
import type { FailureCode } from '../../api/interview.ts'
import type { Lead } from '../../api/leads.ts'
import { type Mark, type MarkKind, readMarks } from '../../api/marks.ts'
import type { ModelProvider } from '../../api/modelProviders.ts'
import { failed, type GetToken, whyNot } from '../../api/request.ts'
import { Confirm } from '../controls/Confirm.tsx'
import { showKeepingFocus } from '../controls/showKeepingFocus.ts'
import { AskAboutButton } from '../job/AskAboutButton.tsx'
import { focusBesideGone } from '../job/focusBesideGone.ts'
import { jobHeading } from '../job/jobHeading.ts'
import { LeadDocuments } from '../job/LeadDocuments.tsx'
import { LeadNote } from '../job/LeadNote.tsx'
import { LeadName, LeadRating } from '../job/LeadParts.tsx'
import { ownFitFact } from '../job/scoreText.ts'
import { spokenPosting } from '../job/spokenPosting.ts'
import { updateCount, updateText } from '../job/updateText.ts'
import { isSameMark, useLeadChanges } from '../job/useLeadChanges.ts'
import { useWritingBeside } from '../job/useWritingBeside.ts'
import type { WritingBeside } from '../job/writingBeside.ts'
import { Facts } from '../panel/Facts.tsx'
import { NoLongerListed } from '../panel/NoLongerListed.tsx'
import { PAGE_PARTS } from '../panel/pageParts.ts'
import { PartHeading } from '../panel/PartHeading.tsx'
import {
  countText,
  type Page,
  type PageRefs,
  type Reading,
  shownMore,
  useListPages,
} from '../panel/useListPages.ts'
import { dayOfMoment, dayText } from '../wording/dayText.ts'
import { LeadWritings } from '../writings/LeadWritings.tsx'
import { type AllWritings, useLeadWritings } from '../writings/useLeadWritings.ts'
import type { Typing } from '../writings/useResumes.ts'
import { joined } from '../writings/useWritings.ts'
import { ApplicationUpdates } from './ApplicationUpdates.tsx'
import type { UpdateOutcome } from './UpdateForm.tsx'

// `did` comes before the day the person gave.
type Words = { jobs: string; none: string; did: string }

const WORDS: Record<MarkKind, Words> = {
  applied: {
    jobs: 'the jobs you applied to',
    none: 'None yet. A lead you say you applied to moves here.',
    did: 'Applied',
  },
  passed: {
    jobs: 'the jobs you passed on',
    none: 'None yet. A lead you pass on moves here.',
    did: 'Passed on',
  },
}

const UNDOING = 'Undoing…'
const UNDONE = 'Undone'
// What is known of the marked posting alone: an open copy on another board is
// a lead again.
const UNDONE_CLOSED =
  'Undone. This job has closed, so it is back among your closed jobs, unless another board lists it.'

type ChangeWords = { running: string; made: string; failed: string; unsure: string }

const CHANGE_WORDS: Record<UpdateChange['do'], ChangeWords> = {
  add: {
    running: 'Saving…',
    made: 'Saved',
    failed: 'Could not save that. Try again.',
    // Sent twice it is two updates, where the others can be sent again.
    unsure: 'Could not tell whether that was saved. Look at the updates before adding it again.',
  },
  correct: {
    running: 'Saving…',
    made: 'Saved',
    failed: 'Could not save that. Try again.',
    unsure: 'Could not tell whether that was saved. Try again: it is safe to press twice.',
  },
  remove: {
    running: 'Removing…',
    made: 'Removed',
    failed: 'Could not remove that. Try again.',
    unsure: 'Could not tell whether that was removed. Try again: it is safe to press twice.',
  },
}

function postingId(mark: Mark): number {
  return mark.posting_id
}

function leadId({ lead }: Mark): number {
  return lead.posting_id
}

/**
 * The jobs the signed-in person applied to, or the ones they passed on, newest first,
 * each with its lead as it stood when they marked it and a button to take the mark
 * back. A job they applied to also has its updates, which are added, corrected and
 * removed here, and what is written about it.
 *
 * Undoing an application that has updates asks first, with how many would go. The
 * service is told that number, and when there are more by then it undoes nothing and
 * the question is asked again with the number it gives.
 *
 * An undo whose answer was lost is looked up first, by `useLeadChanges`, and then goes
 * as if answered. One that was not made, or of which that cannot be told, is said
 * beside its job for as long as the list shows that same mark on it. When the job is
 * found to have another mark by then, whether or not that one can be read, nothing of
 * it is taken back: that is said, and the list is read again.
 *
 * The status and alert lines stay on the page, for the reason `StatusLine` gives. A
 * held control has `aria-disabled`, since `disabled` would drop keyboard focus. That
 * stops no press, so its handler must do nothing too. An undone job leaves the list
 * with its button, and `focusBesideGone` says where focus goes. One with words typed
 * since the press stays, as a job that the list no longer has, until they are saved or let go.
 */
export function MarksPanel({
  kind,
  changes = 0,
  provider = null,
  onUndone = () => {},
  onOtherKind = () => {},
  onAsk,
  onWritingEnded = () => {},
  onWritingRefused,
  typing,
}: {
  kind: MarkKind
  /** Each new count has the list read again, as after a lead is marked. */
  changes?: number
  /** Whose key is saved, or null where none is known. */
  provider?: ModelProvider | null
  /** Called after each mark taken back, or that may have been. */
  onUndone?: () => void
  /** Called when an undo finds that the job's mark is now one for the other list. */
  onOtherKind?: () => void
  onAsk?: (lead: Lead) => void
  /**
   * Called when something asked for here to be written ends, with why it failed, or
   * null.
   */
  onWritingEnded?: (failure: FailureCode | null) => void
  /** Called when the service would not begin one. */
  onWritingRefused?: () => void
  /** What the person types over a tailored resume, here or among their leads. */
  typing?: Typing
}) {
  const words = WORDS[kind]
  const heading = useRef<HTMLHeadingElement>(null)
  const countLine = useRef<HTMLParagraphElement>(null)
  const moreButton = useRef<HTMLButtonElement>(null)
  const refs: PageRefs = { heading, countLine, moreButton }
  const readPage = useCallback(
    (getToken: GetToken, offset: number, signal: AbortSignal) =>
      readMarks(getToken, kind, offset, signal),
    [kind],
  )
  const [notUndone, setNotUndone] = useState<{ mark: Mark; text: string } | null>(null)
  const [asking, setAsking] = useState<{ mark: Mark; updates: number } | null>(null)
  const [status, setStatus] = useState('')
  // How many are shown since the last press of Show more, until another list takes
  // its place or something else is said.
  const [loaded, setLoaded] = useState('')
  const listShown = useCallback((list: Page<Mark>, asked: Reading, onMore: boolean): void => {
    const { items } = list
    setLoaded(asked === 'more' ? shownMore(list, onMore) : '')
    // A job may have left the list and come back with a new mark. What was said or
    // asked of the old one is not true of that.
    const forgetGone = <Kept extends { mark: Mark }>(kept: Kept | null): Kept | null =>
      kept !== null && items.some((mark) => isSameMark(mark, kept.mark)) ? kept : null
    setNotUndone(forgetGone)
    setAsking(forgetGone)
  }, [])
  // There is nothing to search these by.
  const { shown, rows, isGone, reading, failure, retry, more, refresh, changed, change, drop, hold, isRead } =
    useListPages(readPage, postingId, changes, refs, null, listShown)
  const changing = useLeadChanges()
  const writings = useLeadWritings(
    rows.map(leadId),
    provider,
    onWritingEnded,
    typing,
    onWritingRefused,
    isRead,
  )

  // The list goes by when a job was marked, so nothing of it moves.
  const beside = useWritingBeside(hold, (id, now, said) => {
    if (now === null) {
      changed()
      return
    }
    setStatus(said)
    setLoaded('')
    setNotUndone((before) => (before?.mark.posting_id === id ? null : before))
    writings.forget()
    change(id, (mark) => ({ ...mark, ...now }))
  })

  const forgetNotUndone = (): void => {
    setNotUndone(null)
    beside.forget()
  }

  const undo = async (mark: Mark, item: Element | null): Promise<void> => {
    if (changing.held) {
      return
    }
    forgetNotUndone()
    if (beside.stops(mark.posting_id)) {
      return
    }
    setLoaded('')
    writings.forget()
    const told = asking?.mark.posting_id === mark.posting_id ? asking.updates : 0
    if (told === 0) {
      // A question open on another job goes: there is one at a time.
      const updates = mark.updates.length
      setAsking(updates > 0 ? { mark, updates } : null)
      if (updates > 0) {
        return
      }
    }
    setStatus(UNDOING)
    const outcome = await changing.undo(mark, told)
    if (outcome === null) {
      return
    }
    if (outcome !== 'undone' && 'notMade' in outcome && outcome.newer === undefined) {
      setStatus('')
      setNotUndone({ mark, text: outcome.notMade })
      // It may have gone all the same, or go yet: Show more would then miss one.
      changed()
      onUndone()
      return
    }
    if (outcome !== 'undone' && ('notMade' in outcome || 'marked' in outcome)) {
      const [newer, said] =
        'marked' in outcome
          ? [outcome.marked.kind, outcome.refused]
          : [outcome.newer, outcome.notMade]
      // Said in the line that stays: a job marked as the other kind leaves this list. A
      // question open about the mark that went closes once the list is read again.
      setStatus(`${spokenPosting(mark.lead)}: ${said}`)
      refresh()
      onUndone()
      if (newer !== kind) {
        onOtherKind()
      }
      return
    }
    if (outcome !== 'undone' && !('updates' in outcome)) {
      setStatus('')
      setNotUndone({ mark, text: outcome.refused })
      return
    }
    if (outcome !== 'undone') {
      // Asked before the list is read again, so that the question has focus by
      // then, and not the button it replaces, whose loss sends it to the heading.
      flushSync(() => {
        setStatus(`Nothing was undone: this application has ${updateCount(outcome.updates)}.`)
        setAsking({ mark, updates: outcome.updates })
      })
      refresh()
      return
    }
    setStatus(mark.still_open ? UNDONE : UNDONE_CLOSED)
    if (beside.hasWords(mark.posting_id)) {
      // Typed since the button was pressed: `drop` leaves the job in its place for them.
      showKeepingFocus(jobHeading(item), () => {
        setAsking(null)
      })
    } else {
      setAsking(null)
      focusBesideGone(item, heading.current)
    }
    drop(mark.posting_id)
    onUndone()
  }

  const changeUpdate = async (id: number, wanted: UpdateChange): Promise<UpdateOutcome> => {
    if (changing.held) {
      return null
    }
    const words = CHANGE_WORDS[wanted.do]
    setStatus(words.running)
    forgetNotUndone()
    setLoaded('')
    writings.forget()
    const outcome = await changing.update(id, wanted)
    if (outcome === null) {
      return null
    }
    if (outcome === 'unknown') {
      setStatus('')
      // It may have been made, so what there is now is shown.
      refresh()
      return { problem: words.unsure }
    }
    if (failed(outcome)) {
      if (typeof outcome === 'object' && wanted.do === 'remove') {
        // The job is no longer marked: it leaves the list, and the question
        // with it, so this is said in the line that stays.
        setStatus(outcome.refused)
        refresh()
        return null
      }
      setStatus('')
      // What is shown may be what did not fit. It is left until the next read,
      // which could take away the form that holds what was typed.
      changed()
      return { problem: whyNot(outcome, words.failed) }
    }
    // The page shows the change before this resolves, since the caller then looks there
    // for where to put focus.
    flushSync(() => {
      setStatus(words.made)
      // It named a number that may be another now.
      setAsking(null)
      change(id, (mark) => ({ ...mark, updates: updatesAfter(mark.updates, outcome) }))
    })
    return 'made'
  }

  let problem = ''
  if (failure?.of === 'list') {
    const act = shown === null ? 'load' : 'refresh'
    problem = whyNot(failure.why, `Could not ${act} ${words.jobs}.`)
  } else if (failure?.of === 'more') {
    problem = whyNot(failure.why, 'Could not load more. Try again.')
  }

  return (
    <section aria-labelledby={PAGE_PARTS[kind].id}>
      <PartHeading part={PAGE_PARTS[kind]} ref={heading} />
      <p role="status">
        {reading === null ? joined(status || loaded, writings.said) : `Loading ${words.jobs}…`}
      </p>
      <p role="alert">{joined(problem, writings.problem)}</p>
      {(failure?.of === 'list' || reading === 'retry') && (
        <button type="button" aria-disabled={reading !== null} onClick={retry}>
          Retry <span className="visually-hidden">{words.jobs}</span>
        </button>
      )}
      {shown !== null &&
        (rows.length === 0 ? (
          <p>{words.none}</p>
        ) : (
          <>
            <ul aria-label={`${PAGE_PARTS[kind].heading}, newest first`}>
              {rows.map((mark) => (
                <MarkItem
                  key={mark.posting_id}
                  mark={mark}
                  isGone={isGone(mark.posting_id)}
                  held={changing.held}
                  problem={
                    notUndone?.mark.posting_id === mark.posting_id
                      ? notUndone.text
                      : beside.refusal(mark.posting_id)
                  }
                  losing={asking?.mark.posting_id === mark.posting_id ? asking.updates : null}
                  onUndo={(item) => {
                    void undo(mark, item)
                  }}
                  onKeep={() => {
                    flushSync(() => {
                      setAsking(null)
                      forgetNotUndone()
                    })
                  }}
                  onChangeUpdate={(wanted) => changeUpdate(mark.posting_id, wanted)}
                  beside={beside.of(mark.posting_id, mark.lead)}
                  onAsk={onAsk}
                  writings={writings}
                />
              ))}
            </ul>
            <p ref={countLine} tabIndex={-1}>
              {countText(shown)}.
            </p>
            {/* Said on the alert line too, which is far above for whoever sees the page. */}
            {failure?.of === 'more' && <p>{problem}</p>}
            {shown.items.length < shown.total && (
              <button
                ref={moreButton}
                type="button"
                aria-disabled={reading !== null}
                onClick={() => {
                  if (reading === null) {
                    setStatus('')
                    setLoaded('')
                  }
                  more()
                }}
              >
                Show more <span className="visually-hidden">of {words.jobs}</span>
              </button>
            )}
          </>
        ))}
    </section>
  )
}

/** The day the person gave for it, else the day they marked it. */
function whenMarked({ kind, happened_on, marked_at }: Mark): string {
  return happened_on === null
    ? `Marked ${dayOfMoment(marked_at)}`
    : `${WORDS[kind].did} ${dayText(happened_on)}`
}

/**
 * A marked job. `losing` is null until its undo is asked about, in place of the
 * Undo button, and then how many updates would go.
 */
function MarkItem({
  mark,
  isGone,
  held,
  problem,
  losing,
  onUndo,
  onKeep,
  onChangeUpdate,
  beside,
  onAsk,
  writings,
}: {
  mark: Mark
  isGone: boolean
  held: boolean
  problem: string
  losing: number | null
  onUndo: (item: Element | null) => void
  onKeep: () => void
  onChangeUpdate: (wanted: UpdateChange) => Promise<UpdateOutcome>
  beside: WritingBeside
  onAsk: ((lead: Lead) => void) | undefined
  writings: AllWritings
}) {
  const { lead } = mark
  const latest = mark.updates.at(0)
  const item = useRef<HTMLLIElement>(null)
  const undoButton = useRef<HTMLButtonElement>(null)
  return (
    <li ref={item}>
      <LeadName lead={lead} />
      {isGone && <NoLongerListed />}
      <Facts
        facts={[
          whenMarked(mark),
          latest !== undefined && updateText(latest),
          ownFitFact(mark.own_fit),
          !mark.still_open && 'Its posting has closed here',
        ]}
      />
      {mark.reason !== null && <p>Your reason: {mark.reason}</p>}
      <LeadNote lead={lead} listed={mark} under="h3" beside={beside} />
      <LeadDocuments lead={lead} listed={mark} under="h3" beside={beside} />
      {mark.kind === 'applied' && (
        <ApplicationUpdates
          job={spokenPosting(lead)}
          updates={mark.updates}
          held={held}
          onChange={onChangeUpdate}
          onUnsent={beside.onUnsent}
        />
      )}
      {/* As it stood when the job was marked: a later rating changes the lead, not
          this, and nor does a change to their own fit, which is above as it is now. */}
      <details>
        <summary>
          {lead.score === null ? 'Details' : 'How it was rated'}{' '}
          <span className="visually-hidden">
            {lead.score === null ? 'of' : 'for'} {spokenPosting(lead)}
          </span>
        </summary>
        <LeadRating lead={lead} />
      </details>
      {losing === null ? (
        <>
          <button
            ref={undoButton}
            type="button"
            aria-disabled={held}
            aria-label={`Undo the mark on ${spokenPosting(lead)}`}
            onClick={() => {
              onUndo(item.current)
            }}
          >
            Undo
          </button>
          {problem !== '' && <p role="alert">{problem}</p>}
        </>
      ) : (
        <Confirm
          key={losing}
          question={`Undo this application? Its ${updateCount(losing)} ${losing === 1 ? 'goes' : 'go'} with it.`}
          yes="Undo it"
          about={`the mark on ${spokenPosting(lead)}`}
          held={held}
          problem={problem}
          onYes={() => {
            onUndo(item.current)
          }}
          onKeep={() => {
            onKeep()
            undoButton.current?.focus()
          }}
        />
      )}
      {onAsk !== undefined && (
        <p>
          <AskAboutButton
            posting={lead}
            onAsk={() => {
              onAsk(lead)
            }}
          />
        </p>
      )}
      {mark.kind === 'applied' && (
        <LeadWritings lead={lead} listed={mark} under="h3" writings={writings} />
      )}
    </li>
  )
}
