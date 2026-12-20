import { useCallback, useId, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { changeUpdates, type UpdateChange, updatesAfter } from '../api/applicationUpdates.ts'
import { type Mark, type MarkKind, readMarks, undoMark } from '../api/marks.ts'
import { ApplicationUpdates } from './ApplicationUpdates.tsx'
import { dateText } from './dateText.ts'
import { Facts } from './Facts.tsx'
import { focusHere } from './focusHere.ts'
import { LeadName, LeadRating } from './LeadParts.tsx'
import { spokenPosting } from './spokenPosting.ts'
import type { UpdateOutcome } from './UpdateForm.tsx'
import { updateText } from './updateText.ts'
import { useMarking } from './useMarking.ts'
import { type PageRefs, usePages } from './usePages.ts'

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
const NOT_UNDONE = 'Could not undo that. Try again.'

type ChangeWords = { running: string; made: string; failed: string }

const SAVE: ChangeWords = {
  running: 'Saving…',
  made: 'Saved',
  failed: 'Could not save that. Try again.',
}
const REMOVE: ChangeWords = {
  running: 'Removing…',
  made: 'Removed',
  failed: 'Could not remove that. Try again.',
}

function postingId(mark: Mark): number {
  return mark.posting_id
}

/**
 * The jobs the signed-in person applied to, or the ones they passed on, newest
 * first, each with its lead as it stood when they marked it and a button to
 * take the mark back. More are read as they are asked for; `changes` has the
 * list read again, as after a lead is marked, and `onUndone` is called after
 * each mark taken back, for the page to have the leads read again. A job they
 * applied to also has its updates, which are added, corrected and removed here.
 *
 * The status and alert lines stay on the page, empty when there is nothing to
 * say, so a screen reader hears each change of their words. Buttons are held
 * with aria-disabled rather than disabled, which would drop keyboard focus to
 * the page, and their handlers do nothing meanwhile. An undone job leaves the
 * list with its button: focus goes to the next job's, or to the one before the
 * last, or to the heading once none is left.
 */
export function MarksPanel({
  kind,
  changes = 0,
  onUndone = () => {},
}: {
  kind: MarkKind
  changes?: number
  onUndone?: () => void
}) {
  const words = WORDS[kind]
  const heading = useRef<HTMLHeadingElement>(null)
  const countLine = useRef<HTMLParagraphElement>(null)
  const moreButton = useRef<HTMLButtonElement>(null)
  const refs: PageRefs = { heading, countLine, moreButton }
  const readPage = useCallback(
    (token: string, offset: number, signal: AbortSignal) =>
      readMarks(token, kind, offset, signal),
    [kind],
  )
  const { shown, reading, failed, retry, more, changed, change, drop } = usePages(
    readPage,
    postingId,
    changes,
    refs,
    // There is nothing to search these by.
    null,
  )
  const marking = useMarking()
  const [status, setStatus] = useState('')
  // The mark the last undo failed for.
  const [notUndone, setNotUndone] = useState<number | null>(null)
  const headingId = useId()

  const undo = async (mark: Mark, item: Element | null): Promise<void> => {
    if (marking.held) {
      return
    }
    setStatus(UNDOING)
    setNotUndone(null)
    const outcome = await marking.ask((token, signal) =>
      undoMark(token, mark.posting_id, signal),
    )
    if (outcome === null) {
      return
    }
    if (outcome === 'unavailable') {
      setStatus('')
      setNotUndone(mark.posting_id)
      return
    }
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
    if (marking.held) {
      return null
    }
    const words = wanted.do === 'remove' ? REMOVE : SAVE
    setStatus(words.running)
    setNotUndone(null)
    const outcome = await marking.ask((token, signal) =>
      changeUpdates(token, id, wanted, signal),
    )
    if (outcome === null) {
      return null
    }
    if (outcome === 'unavailable' || 'refused' in outcome) {
      setStatus('')
      // It may have been made all the same, or not fit what is shown.
      changed()
      return { problem: outcome === 'unavailable' ? words.failed : outcome.refused }
    }
    // Shown before this resolves, for what asked to find its place for focus.
    flushSync(() => {
      setStatus(words.made)
      change(id, (mark) => ({ ...mark, updates: updatesAfter(mark.updates, outcome) }))
    })
    return 'made'
  }

  let problem = ''
  if (failed === 'list') {
    problem = `Could not ${shown === null ? 'load' : 'refresh'} ${words.jobs}.`
  }

  return (
    <section aria-labelledby={headingId}>
      <h2 id={headingId} ref={heading} tabIndex={-1}>
        {words.heading}
      </h2>
      <p role="status">{reading === null ? status : `Loading ${words.jobs}…`}</p>
      <p role="alert">{problem}</p>
      {(failed === 'list' || reading === 'retry') && (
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
                  held={marking.held}
                  problem={notUndone === mark.posting_id ? NOT_UNDONE : ''}
                  onUndo={(item) => {
                    void undo(mark, item)
                  }}
                  onChangeUpdate={(wanted) => changeUpdate(mark.posting_id, wanted)}
                />
              ))}
            </ul>
            <p ref={countLine} tabIndex={-1}>
              Showing {shown.items.length} of {shown.total}.
            </p>
            {failed === 'more' && <p role="alert">Could not load more. Try again.</p>}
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

function MarkItem({
  mark,
  held,
  problem,
  onUndo,
  onChangeUpdate,
}: {
  mark: Mark
  held: boolean
  problem: string
  onUndo: (item: Element | null) => void
  onChangeUpdate: (wanted: UpdateChange) => Promise<UpdateOutcome>
}) {
  const { lead } = mark
  const latest = mark.updates.at(0)
  return (
    <li>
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
      <button
        type="button"
        aria-disabled={held}
        aria-label={`Undo the mark on ${spokenPosting(lead)}`}
        onClick={(event) => {
          onUndo(event.currentTarget.closest('li'))
        }}
      >
        Undo
      </button>
      {problem !== '' && <p role="alert">{problem}</p>}
    </li>
  )
}
