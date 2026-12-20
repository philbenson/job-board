import { useAuth } from '@clerk/react'
import { type RefObject, useCallback, useEffect, useRef, useState } from 'react'
import { withToken } from '../api/withToken.ts'
import { showKeepingFocus } from './showKeepingFocus.ts'

/** Some of a list, from its start, and how many it holds in all. */
export type Page<Item> = { items: Item[]; total: number }

/** Reads the page that starts after the first `offset` of what `query` finds. */
export type ReadPage<Item, Query> = (
  token: string,
  offset: number,
  signal: AbortSignal,
  query: Query,
) => Promise<Page<Item> | 'unavailable'>

// What the person is waiting on: the first load, a read they asked for with
// Retry, the next page, or a search. A refresh of the page's own keeps quiet.
type Reading = 'first' | 'retry' | 'more' | 'search' | null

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
 * into view or `changes` does, its next page when asked, and what another
 * query finds when searched. A list already shown stays until a new one
 * replaces it, so a refresh that fails keeps it, and after a search that fails
 * the list is still the one that was there, for reads that follow too.
 *
 * Invariant: only the newest read is ever shown. A read gives up the one
 * before it, and a refresh reads as many pages as are shown, and the one being
 * waited on, so it never shortens the list under the person.
 *
 * The next page joins the list only while that list is the service's, as far as
 * this can tell. After a refresh that failed or was given up, or a change the
 * caller tells of, or when the page counts another total, the whole list is
 * read again instead: what was added at its start would be missing, and what
 * was taken off it would stay.
 *
 * `readPage`, `keyOf` and `onList` must keep their identity between renders.
 * `onList` is called with each list as it is shown, for the state a panel keeps
 * of the one before, and told how many it holds and whether a search found it.
 */
export function usePages<Item, Query>(
  readPage: ReadPage<Item, Query>,
  keyOf: (item: Item) => number,
  changes: number,
  { heading, countLine, moreButton }: PageRefs,
  firstQuery: Query,
  onList?: (total: number, searched: boolean) => void,
) {
  const { getToken } = useAuth()
  const [shown, setShown] = useState<(Page<Item> & { query: Query }) | null>(null)
  const [reading, setReading] = useState<Reading>('first')
  // What the newest answer was a failure of.
  const [failed, setFailed] = useState<'list' | 'more' | 'search' | null>(null)
  // The read under way, if any is.
  const newest = useRef<AbortController | null>(null)
  // `reading`, for a read to look at when it ends.
  const waitedOn = useRef<Reading>('first')
  const held = useRef({ query: firstQuery, pages: 0 })
  const wanted = useRef({ query: firstQuery, pages: 1 })
  // Whether the service's list may be another than the one shown.
  const refreshDue = useRef(false)

  // Reads what is wanted: all of it, or what comes after `start`.
  const read = useCallback(
    function read(start: Page<Item> | null): void {
      refreshDue.current ||= start === null
      newest.current?.abort()
      const controller = new AbortController()
      newest.current = controller
      // A change of what is wanted always starts a new read, so these hold.
      const { query, pages } = wanted.current
      const askPage = (offset: number) =>
        withToken(
          getToken,
          EXCHANGE_TIMEOUT_MS,
          controller.signal,
          (token, signal) => readPage(token, offset, signal, query),
          'unavailable',
        )
      const toRead = start === null ? pages : pages - held.current.pages
      void readOn(start ?? NOTHING, toRead, keyOf, askPage).then((found) => {
        // An aborted read has been replaced by a newer one, or the list has gone.
        if (found === 'aborted') {
          return
        }
        if (found !== 'unavailable' && start !== null && found.total !== start.total) {
          read(null)
          return
        }
        newest.current = null
        const asked = waitedOn.current
        waitedOn.current = null
        if (found === 'unavailable') {
          wanted.current = { ...held.current, pages: Math.max(held.current.pages, 1) }
          setReading(null)
          setFailed(asked === 'more' || asked === 'search' ? asked : 'list')
          return
        }
        held.current = { query, pages }
        refreshDue.current = false
        const onMore =
          moreButton.current !== null && document.activeElement === moreButton.current
        showKeepingFocus(onMore ? countLine.current : heading.current, () => {
          setReading(null)
          setFailed(null)
          setShown({ ...found, query })
          onList?.(found.total, asked === 'search')
        })
      })
    },
    [getToken, readPage, keyOf, onList, heading, countLine, moreButton],
  )

  useEffect(() => {
    function readWhenVisible() {
      if (document.visibilityState === 'visible') {
        read(null)
      }
    }

    read(null)
    document.addEventListener('visibilitychange', readWhenVisible)
    return () => {
      document.removeEventListener('visibilitychange', readWhenVisible)
      newest.current?.abort()
    }
  }, [read, changes])

  const ask = (what: Reading, start: Page<Item> | null): void => {
    waitedOn.current = what
    setReading(what)
    setFailed(null)
    read(start)
  }

  const retry = (): void => {
    if (reading === null) {
      ask('retry', null)
    }
  }

  const more = (): void => {
    if (reading === null && shown !== null) {
      wanted.current = { ...held.current, pages: held.current.pages + 1 }
      ask('more', refreshDue.current ? null : shown)
    }
  }

  /** Shows the first page of what `query` finds, in place of any read under way. */
  const search = (query: Query): void => {
    wanted.current = { query, pages: 1 }
    ask('search', null)
  }

  /** Reads the list again on the panel's own account, as when the page comes back into view. */
  const refresh = (): void => {
    read(null)
  }

  /**
   * Tells that the service's list is no longer the one shown, which stays until
   * the next read. One asked for before that is asked for again.
   */
  const changed = (): void => {
    refreshDue.current = true
    if (newest.current !== null) {
      read(null)
    }
  }

  /**
   * Shows what a change the service made has left of one item, in its place. A
   * read sent before that may still hold the item as it was, so one under way
   * is asked for again.
   */
  const change = (key: number, edit: (item: Item) => Item): void => {
    setShown(
      (page) =>
        page && {
          ...page,
          items: page.items.map((item) => (keyOf(item) === key ? edit(item) : item)),
        },
    )
    if (newest.current !== null) {
      read(null)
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
          ...page,
          items: page.items.filter((item) => keyOf(item) !== key),
          total: Math.max(0, page.total - 1),
        },
    )
    read(null)
  }

  return { shown, reading, failed, retry, more, search, refresh, changed, change, drop }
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
