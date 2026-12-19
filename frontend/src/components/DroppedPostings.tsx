import { useAuth } from '@clerk/react'
import { useEffect, useId, useRef, useState } from 'react'
import {
  fetchDropped,
  FILTERS_TIMEOUT_MS,
  type DroppedRead,
  type FilteredPosting,
  type FilteredPostings,
} from '../api/filters.ts'
import { withToken } from '../api/withToken.ts'
import { FilteredList } from './FilteredList.tsx'
import { LOWER_LEVEL } from './NearbyTitlesPart.tsx'

const MAX_DROPPED = 100 // MAX_DROPPED in the backend's title_filters/routes.py

// What in the person's list or profile lets such a posting back. Keyed by the
// backend's own kinds, so one it adds fails the type check here until the page
// can say what undoes it.
const LETS_BACK: Record<FilteredPosting['kind'], string> = {
  word: 'For a word in your list: take the word off it, or add the job to your target or nearby titles.',
  level: `For a level below yours: add a target or nearby title that names the level. For junior, entry-level and new graduate jobs, ticking “${LOWER_LEVEL}” under Nearby titles does it too.`,
  language: 'For a programming language: add a skill the title names, if you have it.',
}

const LOADING = 'Loading the postings filtered out…'
const NOT_LOADED = 'Could not load the postings filtered out.'
const NOT_REFRESHED = 'Could not refresh the postings filtered out.'

/**
 * The open postings the last scoring run dropped for the signed-in person,
 * each with why. It reads, refreshes, fails and offers Retry as LeadsPanel
 * does, for the reasons given there: only the newest answer is shown, a list
 * already shown stays until a new one replaces it, a refresh keeps quiet, and
 * focus goes to the heading when Retry leaves the page holding it.
 */
export function DroppedPostings() {
  const { getToken } = useAuth()
  const [dropped, setDropped] = useState<FilteredPostings | null>(null)
  // Whether the newest answer was a failure.
  const [failed, setFailed] = useState(false)
  // What the person is waiting on; a refresh is not it.
  const [reading, setReading] = useState<'first' | 'retry' | null>('first')
  // Bumped by Retry, to run the loading effect again.
  const [attempt, setAttempt] = useState(0)
  const headingId = useId()
  const heading = useRef<HTMLHeadingElement>(null)
  const retryButton = useRef<HTMLButtonElement>(null)

  useEffect(() => {
    let controller: AbortController | undefined

    function load() {
      controller?.abort()
      controller = new AbortController()
      void withToken(
        getToken,
        FILTERS_TIMEOUT_MS,
        controller.signal,
        fetchDropped,
        'unavailable',
      ).then((read: DroppedRead) => {
        if (read === 'aborted') {
          return
        }
        setReading(null)
        setFailed(read === 'unavailable')
        if (read !== 'unavailable') {
          setDropped(read.dropped)
          // The heading stays, so it can take focus now, before Retry goes.
          if (retryButton.current !== null && document.activeElement === retryButton.current) {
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
  }, [getToken, attempt])

  function retry(): void {
    if (reading !== null) {
      return
    }
    setReading('retry')
    setFailed(false)
    setAttempt((count) => count + 1)
  }

  return (
    <section aria-labelledby={headingId}>
      <h3 id={headingId} ref={heading} tabIndex={-1}>
        Postings filtered out
      </h3>
      <p>
        As the last scoring run found them; the {MAX_DROPPED} filtered out most recently are shown
        when there are more. A change to your words, titles or skills shows here after the next run.
      </p>
      <p role="status">{reading === null ? '' : LOADING}</p>
      <p role="alert">{failed ? (dropped === null ? NOT_LOADED : NOT_REFRESHED) : ''}</p>
      {(failed || reading === 'retry') && (
        <button
          ref={retryButton}
          type="button"
          aria-disabled={reading !== null}
          onClick={retry}
        >
          Retry <span className="visually-hidden">filtered-out postings</span>
        </button>
      )}
      {dropped !== null &&
        (dropped.postings.length === 0 ? (
          <p>No open posting is filtered out.</p>
        ) : (
          <>
            <ul aria-label="What lets a posting back">
              {Object.entries(LETS_BACK).map(([kind, sentence]) => (
                <li key={kind}>{sentence}</li>
              ))}
            </ul>
            <p>
              Each of these lets back every posting like it, not one alone, and each is then rated
              in its turn, newest first.
            </p>
            <FilteredList
              label="Postings, the most recently filtered out first"
              which="those filtered out most recently"
              list="your list"
              filtered={dropped}
            />
          </>
        ))}
    </section>
  )
}
