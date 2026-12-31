import { useCallback, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import type { FailureCode } from '../../api/interview.ts'
import { EVERY_LEAD, type LeadQuery, type ListedLead, readLeads } from '../../api/leads.ts'
import type { Mark, MarkToMake } from '../../api/marks.ts'
import type { ModelProvider } from '../../api/modelProviders.ts'
import { failed, type GetToken, whyNot } from '../../api/request.ts'
import { spokenPosting } from '../job/spokenPosting.ts'
import { type NotMade, useLeadChanges } from '../job/useLeadChanges.ts'
import { useWritingBeside } from '../job/useWritingBeside.ts'
import type { KeptOnRow } from '../job/writingBeside.ts'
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
import { grouped } from '../wording/textAndNumbers.ts'
import { LeadWritings } from '../writings/LeadWritings.tsx'
import { UnsavedResumeText } from '../writings/UnsavedResumeText.tsx'
import { useLeadWritings } from '../writings/useLeadWritings.ts'
import type { Typing } from '../writings/useResumes.ts'
import { joined } from '../writings/useWritings.ts'
import { LeadActions, type MarkShown } from './LeadActions.tsx'
import { LeadFilter } from './LeadFilter.tsx'
import { LeadList } from './LeadList.tsx'
import { listSaid } from './leadSearchText.ts'
import { useAdriftTexts } from './useAdriftTexts.ts'

const LOADING = 'Loading your leads…'
const NOT_LOADED = 'Could not load your leads.'
const NOT_REFRESHED = 'Could not refresh your leads.'
const NOT_SEARCHED = 'Could not search your leads. Try again.'
const NO_MORE = 'Could not load more. Try again.'
const SAVING = 'Saving…'
const MARKED = 'Saved'
const UNDONE = 'Undone'
const STARRED = 'Starred'
const STARRED_TO_MOVE = 'Starred. It moves up when the list next loads.'
const STARRED_MAY_MOVE = 'Starred. It may move up when the list next loads.'
const UNSTARRED = 'Star removed'

const NO_MARKS: ReadonlyMap<number, Mark> = new Map()
const NO_STARS: ReadonlyMap<number, boolean> = new Map()

type Wanted = 'starred' | 'unstarred' | 'marked' | 'unmarked'

// Whether a lead found in the list shows the change made. The list holds no marked
// lead, so one found in it is not marked. A lead that is not found proves nothing,
// since it may be on a page not read: no list ever shows that a mark was made.
const IS_SHOWN: Record<Wanted, (lead: ListedLead) => boolean> = {
  starred: (lead) => lead.starred,
  unstarred: (lead) => !lead.starred,
  marked: () => false,
  unmarked: () => true,
}

// A change that was not made, as far as is known. `job` names the lead, which
// may have left the list by the time `gone` is said of it, in place of `text`.
// `unfit` is whether what was typed with it is why.
type Problem = {
  postingId: number
  job: string
  wanted: Wanted
  text: string
  gone: string
  unfit: boolean
}

/** Whether a list that loaded after the change shows that it was made after all. */
function wasMade({ postingId, wanted }: Problem, leads: ListedLead[]): boolean {
  return leads.some((lead) => lead.posting_id === postingId && IS_SHOWN[wanted](lead))
}

function postingId(lead: ListedLead): number {
  return lead.posting_id
}

/**
 * The signed-in person's leads, as the backend ordered them, with a form to find some
 * among them, or to find the closed jobs in their place. They are read a page at a time,
 * on mount, and again each time the page comes back into view, so a tab left open picks
 * up the postings scored meanwhile. `useListPages` says which answers are shown. A
 * refresh that fails keeps the list there is, says so, and offers Retry; after a search
 * that fails, the form is what tries again. Everything from a posting is shown as text.
 *
 * A lead the person marks stays in its place, with how it is marked and an Undo, until
 * the next list, which does not hold it. Once a change has been made, no list asked for
 * before it is shown, so a read that is under way starts over. A star given or taken
 * away is a change like any other.
 *
 * A change whose answer was lost is looked up first, by `useLeadChanges`, and then
 * shown as any other if it was made. If it was not, or that cannot be told, the change
 * may still be made, so Show more then reads the whole list again, and not the next
 * page alone. When the lead turns out to have another mark than the one asked for, or
 * than the one undone, that mark is shown, with a sentence that says it.
 *
 * A change that was not made is said beside its lead while the list on show holds it,
 * and otherwise in the panel's alert line, by the job's name: another list can load
 * before the change is answered, or after. It is said until the person searches or
 * makes another change, or a list shows the lead as they wanted it. A sentence that
 * says to press again always stands beside a button that would do what was asked, never
 * one that would undo it, nor where there is none. What came of anything written about
 * a lead is said the same way, by `useWritings`: its lead may have left, or it been
 * closed.
 *
 * The status and alert lines stay on the page, for the reason `StatusLine` gives. Retry
 * stays too, held, while the read it asked for runs. A held control has
 * `aria-disabled`, since `disabled` would drop keyboard focus. That stops no press, so
 * its handler must do nothing too. When a list loads, Retry leaves the page, and so
 * does each lead the list does not hold: if one of them held focus, focus goes to the
 * heading.
 */
export function LeadsPanel({
  changes = 0,
  provider = null,
  onMarked = () => {},
  onAsk,
  onWritingEnded = () => {},
  onWritingRefused,
  typing,
}: {
  /**
   * Each new count has the leads read again: saved weights put them in another
   * order, and a mark undone elsewhere on the page brings one back.
   */
  changes?: number
  /** Whose key is saved, or null where none is known. */
  provider?: ModelProvider | null
  /**
   * Called after each mark or undo, and after one that the service refused or
   * that may have been made. Not for a star, which nothing else on the page shows.
   */
  onMarked?: () => void
  onAsk?: (lead: ListedLead) => void
  /**
   * Called when something asked for here to be written ends, with why it failed, or
   * null.
   */
  onWritingEnded?: (failure: FailureCode | null) => void
  /** Called when the service would not begin one. */
  onWritingRefused?: () => void
  /**
   * What the person types over a tailored resume, held above so that the list of
   * jobs applied to has it too once the lead goes there.
   */
  typing?: Typing
}) {
  const heading = useRef<HTMLHeadingElement>(null)
  const countLine = useRef<HTMLParagraphElement>(null)
  const moreButton = useRef<HTMLButtonElement>(null)
  const refs: PageRefs = { heading, countLine, moreButton }
  // The marks made since the list was read, by the posting shown.
  const [marks, setMarks] = useState(NO_MARKS)
  // Whether a lead has a star now, for each that was given one or lost it since the
  // list was read.
  const [stars, setStars] = useState(NO_STARS)
  const [status, setStatus] = useState('')
  // What the last search found, or how many are shown since the last press of
  // Show more, until another list takes its place or the person asks for anything
  // else: kept longer, it would be read out again as the answer to that.
  const [loaded, setLoaded] = useState('')
  const [problem, setProblem] = useState<Problem | null>(null)
  // The list that loaded last, and the one there was when the running change began.
  // While they are the same, no list has loaded meanwhile.
  const latest = useRef<ListedLead[]>([])
  const beforeChange = useRef<ListedLead[]>([])
  const listShown = useCallback((list: Page<ListedLead>, asked: Reading, onMore: boolean): void => {
    const { items, total } = list
    latest.current = items
    setMarks(NO_MARKS)
    setStars(NO_STARS)
    // The list that loaded has moved it, and shows the star; the other words stay true.
    setStatus((before) =>
      [STARRED, STARRED_TO_MOVE, STARRED_MAY_MOVE].includes(before) ? '' : before,
    )
    if (asked === 'search') {
      setLoaded(total === 1 ? '1 lead found' : `${grouped(total)} leads found`)
    } else {
      setLoaded(asked === 'more' ? shownMore(list, onMore) : '')
    }
    setProblem((before) => (before !== null && wasMade(before, items) ? null : before))
  }, [])
  // Whether they are still weighing any job, as the last answer that came said.
  const [weighing, setWeighing] = useState(false)
  const readPage = useCallback(
    async (getToken: GetToken, offset: number, signal: AbortSignal, query: LeadQuery) => {
      const read = await readLeads(getToken, query, offset, signal)
      if (read !== 'aborted' && !failed(read)) {
        setWeighing(read.weighing)
      }
      return read
    },
    [],
  )
  const { shown, rows, isGone, reading, failure, retry, more, search, refresh, changed, change, hold, isRead } =
    useListPages(readPage, postingId, changes, refs, EVERY_LEAD, listShown)
  const changing = useLeadChanges()
  const writings = useLeadWritings(
    rows.map(postingId),
    provider,
    onWritingEnded,
    typing,
    onWritingRefused,
    isRead,
  )
  const adrift = useAdriftTexts(writings.resumes, isRead)
  const beside = useWritingBeside(hold, keptBeside)

  function forgetSaid(): void {
    setStatus('')
    setLoaded('')
    adrift.forget()
    writings.forget()
  }

  // The order can go by what is kept beside a lead, so the list is read again. A lead that
  // the next list would not hold stays as it is now until something else asks for one.
  function keptBeside(id: number, now: Partial<KeptOnRow> | null, said: string): void {
    if (now === null) {
      changed()
      return
    }
    flushSync(() => {
      forgetSaid()
      setStatus(said)
      setProblem((before) => (before?.postingId === id ? null : before))
      change(id, (lead) => ({ ...lead, ...now }))
    })
    const leaves =
      marks.has(id) || (shown?.query.still_weighing === true && now.still_weighing === null)
    if (leaves) {
      changed()
    } else {
      refresh()
    }
  }

  function find(query: LeadQuery): void {
    if (beside.stopsSearch()) {
      return
    }
    forgetSaid()
    setProblem(null)
    search(query)
  }

  function askAgain(ask: () => void): void {
    if (reading === null) {
      forgetSaid()
      ask()
    }
  }

  // Shown before the next line runs, so the lead's buttons can move focus.
  function showChange(id: number, mark: Mark | null, say: () => void): void {
    flushSync(() => {
      say()
      setMarks((made) => {
        const left = new Map(made)
        if (mark === null) {
          left.delete(id)
        } else {
          left.set(id, mark)
        }
        return left
      })
    })
    changed()
    onMarked()
  }

  function startChange(): void {
    if (!changing.held) {
      setStatus(SAVING)
      setLoaded('')
      adrift.forget()
      setProblem(null)
      beside.forget()
      writings.forget()
      beforeChange.current = latest.current
    }
  }

  function notChanged(
    lead: ListedLead,
    wanted: Wanted,
    text: string,
    { gone = text, unfit = false }: { gone?: string; unfit?: boolean } = {},
  ): void {
    const said = {
      postingId: lead.posting_id,
      job: spokenPosting(lead),
      wanted,
      text,
      gone,
      unfit,
    }
    const loadedMeanwhile = latest.current !== beforeChange.current
    setStatus('')
    setProblem(loadedMeanwhile && wasMade(said, latest.current) ? null : said)
  }

  // The change may have been made though its answer was lost, or may still be made. The
  // service then has another list than the one shown, and its total need not tell.
  function notKnownMade(lead: ListedLead, wanted: Wanted, { notMade, gone }: NotMade): void {
    notChanged(lead, wanted, notMade, { gone })
    changed()
    if (wanted === 'marked' || wanted === 'unmarked') {
      onMarked()
    }
  }

  async function mark(lead: ListedLead, toMake: MarkToMake): Promise<MarkShown> {
    const id = lead.posting_id
    startChange()
    if (!changing.held && beside.stops(id)) {
      setStatus('')
      return 'unmarked'
    }
    const made = await changing.mark(id, toMake)
    if (made === null) {
      return 'unmarked'
    }
    if ('notMade' in made) {
      notKnownMade(lead, 'marked', made)
      return 'unmarked'
    }
    if ('marked' in made) {
      showChange(id, made.marked, () => {
        notChanged(lead, 'marked', made.refused)
      })
      return 'otherwise'
    }
    if ('refused' in made) {
      notChanged(lead, 'marked', made.refused, { unfit: 'unfit' in made })
      changed()
      onMarked()
      return 'unmarked'
    }
    showChange(id, made.mark, () => {
      setStatus(MARKED)
    })
    return 'as-asked'
  }

  // The mark may name another board's posting of the job than the one shown.
  async function undo(lead: ListedLead, made: Mark): Promise<boolean> {
    startChange()
    const undone = await changing.undo(made)
    if (undone === 'undone') {
      showChange(lead.posting_id, null, () => {
        setStatus(UNDONE)
      })
      // A list read before the undo was made, and shown since, has no such lead.
      if (!latest.current.some(({ posting_id }) => posting_id === lead.posting_id)) {
        refresh()
      }
    } else if (undone !== null && 'notMade' in undone) {
      notKnownMade(lead, 'unmarked', undone)
    } else if (undone !== null && 'marked' in undone) {
      showChange(lead.posting_id, undone.marked, () => {
        notChanged(lead, 'unmarked', undone.refused)
      })
    } else if (undone !== null) {
      notChanged(lead, 'unmarked', undone.refused)
      // The mark stands, so this list is as it was, and is not told of a change.
      if ('updates' in undone) {
        // This list does not show them: the marks below do, once read.
        onMarked()
      }
    }
    return undone === 'undone'
  }

  // The starred leads come first, so one passes those above it that have no star.
  // Among themselves they keep the order asked for, which only the service can tell.
  function starredText(id: number): string {
    if (latest.current !== beforeChange.current) {
      return STARRED
    }
    const items = shown?.items ?? []
    const above = items.slice(0, items.findIndex((lead) => lead.posting_id === id))
    if (above.length === 0) {
      return STARRED
    }
    const passesOne = above.some((lead) => !(stars.get(lead.posting_id) ?? lead.starred))
    return passesOne ? STARRED_TO_MOVE : STARRED_MAY_MOVE
  }

  async function star(lead: ListedLead, starred: boolean): Promise<void> {
    const id = lead.posting_id
    const wanted = starred ? 'starred' : 'unstarred'
    startChange()
    const saved = await changing.star(id, starred)
    if (saved === 'saved') {
      setStatus(starred ? starredText(id) : UNSTARRED)
      setStars((before) => new Map(before).set(id, starred))
      changed()
    } else if (saved !== null && 'refused' in saved) {
      notChanged(lead, wanted, saved.refused)
      changed()
    } else if (saved !== null) {
      notKnownMade(lead, wanted, saved)
    }
  }

  let readProblem = ''
  if (failure?.of === 'list') {
    readProblem = whyNot(failure.why, shown === null ? NOT_LOADED : NOT_REFRESHED)
  } else if (failure?.of === 'search') {
    readProblem = whyNot(failure.why, NOT_SEARCHED)
  } else if (failure?.of === 'more') {
    readProblem = whyNot(failure.why, NO_MORE)
  }
  const problemOnList = rows.some((lead) => lead.posting_id === problem?.postingId)
  const problemElsewhere =
    problem === null || problemOnList ? '' : `${problem.job}: ${problem.gone}`
  const said = reading === null ? status || loaded : LOADING
  const listSays = shown === null ? '' : listSaid(shown.query, rows.length > 0)

  return (
    <section aria-labelledby={PAGE_PARTS.leads.id}>
      <PartHeading part={PAGE_PARTS.leads} ref={heading} />
      <p role="status">{joined(said, ...(reading === null ? [writings.said, ...adrift.said] : []))}</p>
      <p role="alert">{joined(readProblem, problemElsewhere, writings.problem, beside.stopped)}</p>
      {adrift.texts.map(([id, typed]) => (
        <UnsavedResumeText
          key={id}
          typed={typed}
          onward={heading}
          onLetGo={() => {
            writings.resumes.letGo(id, typed.text)
          }}
        />
      ))}
      {(failure?.of === 'list' || reading === 'retry') && (
        <button type="button" aria-disabled={reading !== null} onClick={() => askAgain(retry)}>
          Retry <span className="visually-hidden">leads</span>
        </button>
      )}
      {shown !== null && rows.length === 0 && listSays === '' && (
        <>
          <p>
            No leads to show. A job that you add under{' '}
            <a href={`#${PAGE_PARTS.ownJobs.id}`}>{PAGE_PARTS.ownJobs.heading}</a> is listed at
            once. Others appear when scoring next runs, once your model key and a
            target title are saved. They must match your titles and places, unless
            you pasted their link. Scoring may wait until your profile has gone
            half an hour without a change. A lead leaves when you say you applied
            or pass. If no new leads appear, see whether the line on your saved
            model key, above, says that scoring stopped. If it does not, try a
            shorter or more common title.
          </p>
          <button type="button" onClick={() => find({ ...shown.query, closed: true })}>
            Show closed jobs
          </button>
        </>
      )}
      {shown !== null && (rows.length > 0 || listSays !== '') && (
        <LeadFilter shown={shown.query} weighing={weighing} onFind={find} />
      )}
      {listSays !== '' && <p>{listSays}</p>}
      {shown !== null && rows.length > 0 && (
        <>
          <LeadList
            leads={rows}
            isGone={isGone}
            query={shown.query}
            beside={(lead) => beside.of(lead.posting_id, lead)}
          >
            {(lead, level) => (
              <>
                <LeadActions
                  lead={lead}
                  mark={marks.get(lead.posting_id)}
                  starred={stars.get(lead.posting_id) ?? lead.starred}
                  held={changing.held}
                  problem={
                    problem?.postingId === lead.posting_id
                      ? problem.text
                      : beside.refusal(lead.posting_id)
                  }
                  unfit={problem?.unfit ?? false}
                  onMark={(toMake) => mark(lead, toMake)}
                  onUndo={(made) => undo(lead, made)}
                  onStar={(starred) => {
                    void star(lead, starred)
                  }}
                  onUnsent={() => hold(lead.posting_id)}
                  onAsk={
                    onAsk &&
                    (() => {
                      onAsk(lead)
                    })
                  }
                />
                <LeadWritings
                  lead={lead}
                  listed={lead}
                  under={level}
                  writings={writings}
                  onlyHeld={marks.has(lead.posting_id)}
                />
              </>
            )}
          </LeadList>
          <p ref={countLine} tabIndex={-1}>
            {countText(shown)}.
          </p>
          {/* Said on the alert line too, which is far above for whoever sees the page. */}
          {failure?.of === 'more' && <p>{readProblem}</p>}
          {shown.items.length < shown.total && (
            <button
              ref={moreButton}
              type="button"
              aria-disabled={reading !== null}
              onClick={() => askAgain(more)}
            >
              Show more <span className="visually-hidden">of your leads</span>
            </button>
          )}
        </>
      )}
    </section>
  )
}
