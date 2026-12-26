import { useCallback, useId, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { type UpdateChange, updatesAfter } from '../api/applicationUpdates.ts'
import type { FailureCode } from '../api/interview.ts'
import type { Lead } from '../api/leads.ts'
import { type Mark, type MarkKind, readMarks } from '../api/marks.ts'
import type { ModelProvider } from '../api/modelProviders.ts'
import { failed, type GetToken, whyNot } from '../api/request.ts'
import { ApplicationUpdates } from './ApplicationUpdates.tsx'
import { AskAboutButton } from './AskAboutButton.tsx'
import { Confirm } from './Confirm.tsx'
import { dateText } from './dateText.ts'
import { Facts } from './Facts.tsx'
import { focusHere } from './focusHere.ts'
import { LeadName, LeadRating } from './LeadParts.tsx'
import { LeadWritings } from './LeadWritings.tsx'
import { spokenPosting } from './spokenPosting.ts'
import type { UpdateOutcome } from './UpdateForm.tsx'
import { updateCount, updateText } from './updateText.ts'
import { isSameMark, useLeadChanges } from './useLeadChanges.ts'
import { type AllWritings, useLeadWritings } from './useLeadWritings.ts'
import { type Page, type PageRefs, usePages } from './usePages.ts'
import type { Typing } from './useResumes.ts'
import { joined } from './useWritings.ts'

type Words = { heading: string; jobs: string; none: string }

const WORDS: Record<MarkKind, Words> = {
  applied: {
    heading: 'Jobs you applied to',
    jobs: 'the jobs you applied to',
    none: 'None yet. A lead you say you applied to moves here.',
  },
  passed: {
    heading: 'Jobs you passed on',
    jobs: 'the jobs you passed on',
    none: 'None yet. A lead you pass on moves here.',
  },
}

const UNDOING = 'Undoing…'
const UNDONE = 'Undone'
// What is known of the marked posting alone: an open copy on another board is
// a lead again.
const UNDONE_UNLISTED =
  'Undone. Its board no longer lists this job, so it returns to your leads only if another board does.'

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
 * The jobs the signed-in person applied to, or the ones they passed on, newest
 * first, each with its lead as it stood when they marked it and a button to
 * take the mark back. More are read as they are asked for; `changes` has the
 * list read again, as after a lead is marked, and `onUndone` is called after
 * each mark taken back, or that may have been, for the page to have the leads
 * read again. A job they applied to also has its updates, which are added,
 * corrected and removed here, with `onAsk` a button to ask about it, and the
 * brief and the tailored resume written for it, if they are. `onWritingEnded` is
 * called after each of those asked for here is written or was not, with why, and
 * `onWritingRefused` after each that the service would not begin;
 * `provider` is whose key is saved, which both name as the one they are asked
 * of, and `typing` holds what the person types over a tailored resume, here or
 * among their leads. Undoing one that has any asks first, with how many would
 * go; the service is told that number, and when there are more by then it
 * undoes nothing and the question is asked again with the number it gives. An
 * undo whose answer was lost is looked up first, by `useLeadChanges`, and then
 * goes as if answered; one that was not made, or of which that cannot be told,
 * is said beside its job for as long as the list shows that same mark on it.
 * When the job is found to have another mark by then, whether or not that one
 * can be read, nothing of it is taken back: that is said, the list is read
 * again, and `onOtherKind` is called if the mark is one for the other list, for
 * the page to have that read too.
 *
 * The status and alert lines stay on the page, empty when there is nothing to
 * say, so a screen reader hears each change of their words. Buttons are held
 * with aria-disabled rather than disabled, which would drop keyboard focus to
 * the page, and their handlers do nothing meanwhile. An undone job leaves the
 * list with its button: focus goes to the next job's, or, when it was the last,
 * to the one before it, or to the heading once none is left.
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
  changes?: number
  provider?: ModelProvider | null
  onUndone?: () => void
  onOtherKind?: () => void
  onAsk?: (lead: Lead) => void
  onWritingEnded?: (failure: FailureCode | null) => void
  onWritingRefused?: () => void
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
  // The mark the last undo failed for, and what to say of it.
  const [notUndone, setNotUndone] = useState<{ mark: Mark; text: string } | null>(null)
  // The application whose undo is asked about, and how many updates would go.
  const [asking, setAsking] = useState<{ mark: Mark; updates: number } | null>(null)
  // A job can leave the list and come back marked anew, of which neither is true.
  const listShown = useCallback(({ items }: Page<Mark>): void => {
    const forgetGone = <Kept extends { mark: Mark }>(kept: Kept | null): Kept | null =>
      kept !== null && items.some((mark) => isSameMark(mark, kept.mark)) ? kept : null
    setNotUndone(forgetGone)
    setAsking(forgetGone)
  }, [])
  const { shown, reading, failure, retry, more, refresh, changed, change, drop } = usePages(
    readPage,
    postingId,
    changes,
    refs,
    // There is nothing to search these by.
    null,
    listShown,
  )
  const changing = useLeadChanges()
  const writings = useLeadWritings(
    shown?.items.map(leadId) ?? [],
    provider,
    onWritingEnded,
    typing,
    onWritingRefused,
  )
  const [status, setStatus] = useState('')
  const headingId = useId()

  const undo = async (mark: Mark, item: Element | null): Promise<void> => {
    if (changing.held) {
      return
    }
    setNotUndone(null)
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
      // Said in the line that stays: a job marked as the other kind leaves this list.
      // A question about the mark that went goes with the list that showed it.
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
    setAsking(null)
    setStatus(mark.listed ? UNDONE : UNDONE_UNLISTED)
    if (focusHere(item)) {
      const beside = item?.nextElementSibling ?? item?.previousElementSibling
      // Its own button, the Undo: those of its updates come before it, and may
      // be out of sight.
      const next = beside?.querySelector<HTMLElement>(':scope > button') ?? heading.current
      next?.focus()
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
    setNotUndone(null)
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
    // Shown before this resolves, for what asked to find its place for focus.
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
  }

  return (
    <section aria-labelledby={headingId}>
      <h2 id={headingId} ref={heading} tabIndex={-1}>
        {words.heading}
      </h2>
      <p role="status">
        {reading === null ? joined(status, writings.said) : `Loading ${words.jobs}…`}
      </p>
      <p role="alert">{joined(problem, writings.problem)}</p>
      {(failure?.of === 'list' || reading === 'retry') && (
        <button type="button" aria-disabled={reading !== null} onClick={retry}>
          Retry <span className="visually-hidden">{words.jobs}</span>
        </button>
      )}
      {shown !== null &&
        (shown.items.length === 0 ? (
          <p>{words.none}</p>
        ) : (
          <>
            <ul aria-label={`${words.heading}, newest first`}>
              {shown.items.map((mark) => (
                <MarkItem
                  key={mark.posting_id}
                  mark={mark}
                  held={changing.held}
                  problem={notUndone?.mark.posting_id === mark.posting_id ? notUndone.text : ''}
                  losing={asking?.mark.posting_id === mark.posting_id ? asking.updates : null}
                  onUndo={(item) => {
                    void undo(mark, item)
                  }}
                  onKeep={() => {
                    flushSync(() => {
                      setAsking(null)
                      setNotUndone(null)
                    })
                  }}
                  onChangeUpdate={(wanted) => changeUpdate(mark.posting_id, wanted)}
                  onAsk={onAsk}
                  writings={writings}
                />
              ))}
            </ul>
            <p ref={countLine} tabIndex={-1}>
              Showing {shown.items.length} of {shown.total}.
            </p>
            {failure?.of === 'more' && (
              <p role="alert">{whyNot(failure.why, 'Could not load more. Try again.')}</p>
            )}
            {shown.items.length < shown.total && (
              <button
                ref={moreButton}
                type="button"
                aria-disabled={reading !== null}
                onClick={more}
              >
                Show more <span className="visually-hidden">of {words.jobs}</span>
              </button>
            )}
          </>
        ))}
    </section>
  )
}

/**
 * A marked job. `losing` is null until its undo is asked about, in place of the
 * Undo button, and then how many updates would go.
 */
function MarkItem({
  mark,
  held,
  problem,
  losing,
  onUndo,
  onKeep,
  onChangeUpdate,
  onAsk,
  writings,
}: {
  mark: Mark
  held: boolean
  problem: string
  losing: number | null
  onUndo: (item: Element | null) => void
  onKeep: () => void
  onChangeUpdate: (wanted: UpdateChange) => Promise<UpdateOutcome>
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
      <Facts
        facts={[
          `Marked ${dateText(mark.marked_at)}`,
          latest !== undefined && updateText(latest),
          !mark.listed && 'No longer listed on its board',
        ]}
      />
      {mark.reason !== null && <p>Your reason: {mark.reason}</p>}
      {mark.kind === 'applied' && (
        <ApplicationUpdates
          job={spokenPosting(lead)}
          updates={mark.updates}
          held={held}
          onChange={onChangeUpdate}
        />
      )}
      {/* As it stood when the job was marked: a later rating changes the lead,
          not this. */}
      <details>
        <summary>
          How it was rated <span className="visually-hidden">for {spokenPosting(lead)}</span>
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
      {/* In a paragraph of its own: the first button right in the item is the
          one focus goes to after an undo, and that is the Undo. */}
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
