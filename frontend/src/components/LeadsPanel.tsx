import { useAuth } from '@clerk/react'
import { type ReactNode, useEffect, useId, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import { fetchLeads, type Lead, type LeadsRead, type Loaded } from '../api/leads.ts'
import { type Mark, markLead, type MarkToMake, undoMark } from '../api/marks.ts'
import { withToken } from '../api/withToken.ts'
import { LeadActions } from './LeadActions.tsx'
import { LeadName, LeadRating } from './LeadParts.tsx'
import { useMarking } from './useMarking.ts'

// One limit for each exchange, Clerk's session token included, so a token
// that never comes is no reply too. The request's own limit is as long and
// starts later, so this one is always the one that gives up.
const EXCHANGE_TIMEOUT_MS = 5_000

const LOADING = 'Loading your leads…'
const NOT_LOADED = 'Could not load your leads.'
const NOT_REFRESHED = 'Could not refresh your leads.'
const SAVING = 'Saving…'
const MARKED = 'Saved'
const UNDONE = 'Undone'
const NOT_MARKED = 'Could not save that. Try again.'
const NOT_UNDONE = 'Could not undo that. Try again.'

// What the person is waiting on: the first load, or a read they asked for
// with Retry. A refresh as the page comes back into view, or after `changes`,
// keeps quiet.
type Reading = 'first' | 'retry' | null

type Problem = { postingId: number; text: string }

/**
 * The signed-in person's leads, best first, as the backend ordered them.
 * Asks on mount, and again each time the page comes back into view, so a tab
 * left open picks up the postings scored meanwhile, and each time `changes`
 * does: a save of the weights puts the leads in another order, and a mark
 * undone elsewhere on the page brings one back. Only the newest answer is ever
 * shown, and a list already shown stays until a new list replaces it: a refresh
 * that fails keeps it, says so, and offers Retry. Everything from a posting is
 * shown as text.
 *
 * A lead the person marks stays in its place, with how it is marked and an
 * Undo, until the next list, which does not hold it. Invariant: no list asked
 * for before a change is shown after it, so a change starts a read that is
 * under way again. `onMarked` is called after each change, and after a mark
 * refused because the job has another, for the page to have what shows the
 * marks read again.
 *
 * The status and alert lines stay on the page, empty when there is nothing to
 * say, so a screen reader hears each change of their words. Retry stays on
 * the page while the read it asked for runs, held with aria-disabled rather
 * than disabled, which would drop keyboard focus to the page, and its handler
 * does nothing meanwhile. When a list loads, Retry leaves the page: if it
 * held focus, focus goes to the heading rather than to the page; otherwise
 * focus stays where it is.
 */
export function LeadsPanel({
  changes = 0,
  onMarked = () => {},
}: {
  changes?: number
  onMarked?: () => void
}) {
  const { getToken } = useAuth()
  // The newest list the service gave, kept through any failure since.
  const [loaded, setLoaded] = useState<Loaded | null>(null)
  // Whether the newest answer was a failure.
  const [failed, setFailed] = useState(false)
  const [reading, setReading] = useState<Reading>('first')
  // Bumped by Retry, and by a change made during a read, to run the loading
  // effect again.
  const [attempt, setAttempt] = useState(0)
  // The marks made since the list was asked for, by the posting shown.
  const [marks, setMarks] = useState<ReadonlyMap<number, Mark>>(new Map())
  const [status, setStatus] = useState('')
  // The lead the last change failed for, and what to say of it.
  const [problem, setProblem] = useState<Problem | null>(null)
  const marking = useMarking()
  const underWay = useRef(false)
  const headingId = useId()
  const heading = useRef<HTMLHeadingElement>(null)
  const retryButton = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    let controller: AbortController | undefined

    function load() {
      controller?.abort()
      controller = new AbortController()
      underWay.current = true
      // No token to give is no answer either.
      void withToken(
        getToken,
        EXCHANGE_TIMEOUT_MS,
        controller.signal,
        fetchLeads,
        'unavailable',
      ).then((read: LeadsRead) => {
        // An aborted load has been replaced by a newer one, or belongs to an
        // effect that has been cleaned up; see ServiceStatus for why its
        // answer must not be shown.
        if (read === 'aborted') {
          return
        }
        underWay.current = false
        setReading(null)
        if (read === 'unavailable') {
          setFailed(true)
        } else {
          setFailed(false)
          setLoaded(read)
          setMarks(new Map())
          // Retry leaves the page with this answer. The heading stays, so it
          // can take focus now, before Retry goes.
          const retryFocused =
            retryButton.current !== null &&
            document.activeElement === retryButton.current
          if (retryFocused) {
            heading.current?.focus()
          }
        }
      })
    }

    function loadWhenVisible() {
      if (document.visibilityState === 'visible') {
        load()
      }
    }

    load()
    document.addEventListener('visibilitychange', loadWhenVisible)
    return () => {
      document.removeEventListener('visibilitychange', loadWhenVisible)
      controller?.abort()
    }
  }, [getToken, attempt, changes])

  function retry(): void {
    if (reading !== null) {
      return
    }
    setReading('retry')
    setFailed(false)
    setAttempt((count) => count + 1)
  }

  // Shown before the next line runs, so the lead's buttons can move focus.
  function showChange(postingId: number, mark: Mark | null): void {
    flushSync(() => {
      setStatus(mark === null ? UNDONE : MARKED)
      setMarks((made) => {
        const left = new Map(made)
        if (mark === null) {
          left.delete(postingId)
        } else {
          left.set(postingId, mark)
        }
        return left
      })
    })
    if (underWay.current) {
      setAttempt((count) => count + 1)
    }
    onMarked()
  }

  function startChange(): void {
    if (!marking.held) {
      setStatus(SAVING)
      setProblem(null)
    }
  }

  function notChanged(postingId: number, text: string): void {
    setStatus('')
    setProblem({ postingId, text })
  }

  async function mark(postingId: number, toMake: MarkToMake): Promise<boolean> {
    startChange()
    const made = await marking.ask((token, signal) =>
      markLead(token, postingId, toMake, signal),
    )
    if (made === null) {
      return false
    }
    if (made === 'unavailable') {
      notChanged(postingId, NOT_MARKED)
      return false
    }
    if ('refused' in made) {
      notChanged(postingId, made.refused)
      onMarked()
      return false
    }
    showChange(postingId, made.mark)
    return true
  }

  // The mark may name another board's posting of the job than the one shown.
  async function undo(postingId: number, made: Mark): Promise<boolean> {
    startChange()
    const undone = await marking.ask((token, signal) =>
      undoMark(token, made.posting_id, signal),
    )
    if (undone === 'unavailable') {
      notChanged(postingId, NOT_UNDONE)
    } else if (undone === 'undone') {
      showChange(postingId, null)
    }
    return undone === 'undone'
  }

  let readProblem = ''
  if (failed) {
    readProblem = loaded === null ? NOT_LOADED : NOT_REFRESHED
  }

  return (
    <section aria-labelledby={headingId}>
      <h2 id={headingId} ref={heading} tabIndex={-1}>
        Your leads
      </h2>
      <p role="status">{reading === null ? status : LOADING}</p>
      <p role="alert">{readProblem}</p>
      {(failed || reading === 'retry') && (
        <button
          ref={retryButton}
          type="button"
          aria-disabled={reading !== null}
          onClick={retry}
        >
          Retry <span className="visually-hidden">leads</span>
        </button>
      )}
      {loaded !== null &&
        (loaded.leads.length === 0 ? (
          <p>
            No leads yet. Leads appear once your model key and at least one
            target title are saved and scoring next runs. Only postings that
            match your titles and places are scored; if none appear, try a
            shorter or more common title.
          </p>
        ) : (
          <LeadList leads={loaded.leads} total={loaded.total}>
            {(lead) => (
              <LeadActions
                lead={lead}
                mark={marks.get(lead.posting_id)}
                held={marking.held}
                problem={problem?.postingId === lead.posting_id ? problem.text : ''}
                onMark={(toMake) => mark(lead.posting_id, toMake)}
                onUndo={(made) => undo(lead.posting_id, made)}
              />
            )}
          </LeadList>
        ))}
    </section>
  )
}

/** The leads in their order, each with what `children` gives it under its rating. */
function LeadList({
  leads,
  total,
  children,
}: {
  leads: Lead[]
  total: number
  children: (lead: Lead) => ReactNode
}) {
  return (
    <>
      {/* Scoring rates each posting once per person, so a change of profile
          re-scores nothing already rated. */}
      <p>
        Each lead was rated against your profile as it was when the lead was
        scored. A change to your profile applies to postings rated after it.
      </p>
      {/* Scoring takes the newest unrated postings first, a capped number
          each run; the cap is left out so it can change without the page. */}
      <p>
        Newer postings are rated first; older ones follow on later runs while
        there is room.
      </p>
      {/* Unlike the ratings, the order is worked out again at each read. */}
      <p>
        The order follows your weights, and the pay and places in your profile,
        as they were when this list last loaded.
      </p>
      <ol aria-label="Your leads, best first">
        {leads.map((lead) => (
          <li key={lead.posting_id}>
            <LeadName lead={lead} />
            <LeadRating lead={lead} />
            {children(lead)}
          </li>
        ))}
      </ol>
      {total > leads.length && (
        <p>
          Showing the best {leads.length} of {total}.
        </p>
      )}
    </>
  )
}
