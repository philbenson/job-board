import { useAuth } from '@clerk/react'
import { useEffect, useId, useRef, useState } from 'react'
import {
  fetchDropped,
  FILTERS_TIMEOUT_MS,
  type DroppedRead,
  type FilteredPostings,
} from '../api/filters.ts'
import { withToken } from '../api/withToken.ts'
import { FilteredList } from './FilteredList.tsx'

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
        As the last scoring run found them. A change to your words, titles or skills shows here
        after the next one.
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
          Retry
        </button>
      )}
      {dropped !== null &&
        (dropped.postings.length === 0 ? (
          <p>No open posting is filtered out.</p>
        ) : (
          <FilteredList
            label="Postings filtered out, newest first"
            list="your list"
            filtered={dropped}
          />
        ))}
    </section>
  )
}
