import { useAuth } from '@clerk/react'
import { type RefObject, useCallback, useEffect, useRef, useState } from 'react'
import { withToken } from '../api/withToken.ts'
import { showKeepingFocus } from './showKeepingFocus.ts'

/** Some of a list, from its start, and how many it holds in all. */
export type Page<Item> = { items: Item[]; total: number }

/** Reads the page that starts after the first `offset` of a list. */
export type ReadPage<Item> = (
  token: string,
  offset: number,
  signal: AbortSignal,
) => Promise<Page<Item> | 'unavailable'>

// What the person is waiting on: the first load, a read they asked for with
// Retry, or the next page. A refresh of the page's own keeps quiet.
type Reading = 'first' | 'retry' | 'more' | null

/**
 * Where focus goes when the control that holds it leaves the page: from "Show
 * more" to the line that counts the list, and from any other, as Retry or an
 * item the new list does not hold, to the heading.
 */
export type PageRefs = {
  heading: RefObject<HTMLHeadingElement | null>
  countLine: RefObject<HTMLParagraphElement | null>
  moreButton: RefObject<HTMLButtonElement | null>
}

const NOTHING = { items: [], total: 0 }

// One limit for each page, Clerk's session token included.
const EXCHANGE_TIMEOUT_MS = 5_000

/**
 * A list read a page at a time: on mount, again each time the page comes back
 * into view or `changes` does, and its next page when asked. A list already
 * shown stays until a new one replaces it, so a refresh that fails keeps it.
 *
 * Invariant: only the newest read is ever shown. A read gives up the one
 * before it, and a refresh reads as many pages as are shown, and the one being
 * waited on, so it never shortens the list under the person.
 *
 * The next page joins the list only while that list is the service's, as far as
 * this can tell. After a refresh that failed or was given up, or when the page
 * counts another total, the whole list is read again instead: what was added at
 * its start would be missing, and what was taken off it would stay.
 *
 * `readPage` and `keyOf` must keep their identity between renders.
 */
export function usePages<Item>(
  readPage: ReadPage<Item>,
  keyOf: (item: Item) => number,
  changes: number,
  { heading, countLine, moreButton }: PageRefs,
) {
  const { getToken } = useAuth()
  const [shown, setShown] = useState<Page<Item> | null>(null)
  const [reading, setReading] = useState<Reading>('first')
  // What the newest answer was a failure of.
  const [failed, setFailed] = useState<'list' | 'more' | null>(null)
  const newest = useRef<AbortController | null>(null)
  const pagesShown = useRef(0)
  const pagesWanted = useRef(1)
  // Whether a refresh was asked for that has not been shown.
  const refreshDue = useRef(false)

  // Reads what is wanted: all of it, or what comes after `start`. `what` is
  // what to say could not be read.
  const read = useCallback(
    function read(start: Page<Item> | null, what: 'list' | 'more'): void {
      refreshDue.current ||= start === null
      newest.current?.abort()
      const controller = new AbortController()
      newest.current = controller
      const askPage = (offset: number) =>
        withToken(
          getToken,
          EXCHANGE_TIMEOUT_MS,
          controller.signal,
          (token, signal) => readPage(token, offset, signal),
          'unavailable',
        )
      // A change of what is wanted always starts a new read, so these hold.
      const wanted = pagesWanted.current
      const pages = start === null ? wanted : wanted - pagesShown.current
      void readOn(start ?? NOTHING, pages, keyOf, askPage).then((found) => {
        // An aborted read has been replaced by a newer one, or the list has gone.
        if (found === 'aborted') {
          return
        }
        if (found === 'unavailable') {
          pagesWanted.current = Math.max(pagesShown.current, 1)
          setReading(null)
          setFailed(what)
          return
        }
        if (start !== null && found.total !== start.total) {
          read(null, what)
          return
        }
        pagesShown.current = wanted
        refreshDue.current = false
        const onMore =
          moreButton.current !== null && document.activeElement === moreButton.current
        showKeepingFocus(onMore ? countLine.current : heading.current, () => {
          setReading(null)
          setFailed(null)
          setShown(found)
        })
      })
    },
    [getToken, readPage, keyOf, heading, countLine, moreButton],
  )

  useEffect(() => {
    function readWhenVisible() {
      if (document.visibilityState === 'visible') {
        read(null, 'list')
      }
    }

    read(null, 'list')
    document.addEventListener('visibilitychange', readWhenVisible)
    return () => {
      document.removeEventListener('visibilitychange', readWhenVisible)
      newest.current?.abort()
    }
  }, [read, changes])

  const retry = (): void => {
    if (reading === null) {
      setReading('retry')
      setFailed(null)
      read(null, 'list')
    }
  }

  const more = (): void => {
    if (reading === null && shown !== null) {
      setReading('more')
      setFailed(null)
      pagesWanted.current = pagesShown.current + 1
      read(refreshDue.current ? null : shown, 'more')
    }
  }

  /**
   * Takes an item the service has let go off the list, and reads the list
   * again: a read sent before that may still hold it.
   */
  const drop = (key: number): void => {
    setShown(
      (page) =>
        page && {
          items: page.items.filter((item) => keyOf(item) !== key),
          total: Math.max(0, page.total - 1),
        },
    )
    read(null, 'list')
  }

  return { shown, reading, failed, retry, more, drop }
}

/**
 * `start` with the next `pages` pages after it, or with as many as there are.
 * An item a page repeats, as when the list grew at its start, is held once.
 */
async function readOn<Item>(
  start: Page<Item>,
  pages: number,
  keyOf: (item: Item) => number,
  askPage: (offset: number) => Promise<Page<Item> | 'unavailable' | 'aborted'>,
): Promise<Page<Item> | 'unavailable' | 'aborted'> {
  let found = start
  for (let page = 0; page < pages && (page === 0 || found.items.length < found.total); page++) {
    const next = await askPage(found.items.length)
    if (next === 'unavailable' || next === 'aborted') {
      return next
    }
    const known = new Set(found.items.map(keyOf))
    const added = next.items.filter((item) => !known.has(keyOf(item)))
    found = { items: [...found.items, ...added], total: next.total }
  }
  return found
}
