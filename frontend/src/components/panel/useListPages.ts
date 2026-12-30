import { useAuth } from '@clerk/react'
import { type RefObject, useCallback, useEffect, useRef, useState } from 'react'
import { failed, type GetToken, type NoAnswer, type Outcome, type Refused } from '../../api/request.ts'
import { showKeepingFocus } from '../controls/showKeepingFocus.ts'
import { grouped } from '../wording/textAndNumbers.ts'
import { whenVisible } from './whenVisible.ts'

/** Some of a list, from its start, and how many it holds in all. */
export type Page<Item> = { items: Item[]; total: number }

/** How much of a list is shown. */
export function countText({ items, total }: Page<unknown>): string {
  return `Showing ${grouped(items.length)} of ${grouped(total)}`
}

/**
 * What to say once the next page has joined the list. `onMore` is whether "Show
 * more" held focus: nothing is said if so once all are shown, since the button has
 * then gone and focus is on the count, which is read out.
 */
export function shownMore(list: Page<unknown>, onMore: boolean): string {
  return onMore && list.items.length >= list.total ? '' : countText(list)
}

/** Reads the page that starts after the first `offset` of what `query` finds. */
export type ReadPage<Item, Query> = (
  getToken: GetToken,
  offset: number,
  signal: AbortSignal,
  query: Query,
) => Promise<Outcome<Page<Item> | Refused>>

/** Why the newest read showed nothing, and what it was a read of. */
export type ReadFailure = { of: 'list' | 'more' | 'search'; why: NoAnswer | Refused }

/**
 * What the person is waiting on: the first load, a read they asked for with
 * Retry, the next page, or a search. A refresh of the page's own keeps quiet.
 */
export type Reading = 'first' | 'retry' | 'more' | 'search' | null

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
 * caller tells of, the whole list is read again instead: what was added at its
 * start would be missing, and what was taken off it would stay. So it is, once,
 * when a page shows that the list changed since the page before it, by counting
 * another total or by repeating an item: another can have moved the other way,
 * and be on neither. When it changes under that reading too, what came is shown,
 * and the next page asked for reads the whole list.
 *
 * An item whose form holds words not sent yet would leave with them once others
 * moved it past the pages shown. So a refresh reads on until it has every item
 * the panel tells of through `hold`, and the pages up to it are shown. One it does
 * not find may have moved to a page already read, as one item left the list and another
 * joined it, which no total shows: so the list is read once more. One that this does
 * not find either goes, its words with it, and makes the list no longer. Past the pages
 * shown a reading asks for no more items than the list had as it began, and stops at a
 * page that adds none: a list that changes meanwhile might otherwise be read without end.
 *
 * `readPage`, `keyOf` and `onList` must keep their identity between renders.
 * `onList` is called with each list as it is shown, for the state a panel keeps
 * of the one before, and told what the person was waiting on and whether "Show
 * more" held focus.
 */
export function useListPages<Item, Query>(
  readPage: ReadPage<Item, Query>,
  keyOf: (item: Item) => number,
  changes: number,
  { heading, countLine, moreButton }: PageRefs,
  firstQuery: Query,
  onList?: (list: Page<Item>, asked: Reading, onMore: boolean) => void,
) {
  const { getToken } = useAuth()
  const [shown, setShown] = useState<(Page<Item> & { query: Query }) | null>(null)
  const [reading, setReading] = useState<Reading>('first')
  const [failure, setFailure] = useState<ReadFailure | null>(null)
  // Whether a read is under way, one that `reading` keeps quiet about too.
  const [isRead, setIsRead] = useState(true)
  // The read under way, if any is.
  const newest = useRef<AbortController | null>(null)
  // `reading`, for a read to look at when it ends.
  const waitedOn = useRef<Reading>('first')
  const held = useRef({ query: firstQuery, pages: 0 })
  const wanted = useRef({ query: firstQuery, pages: 1 })
  // Whether the service's list may be another than the one shown.
  const refreshDue = useRef(false)
  // The items whose forms hold words, by how many of their forms do.
  const holding = useRef(new Map<number, number>())

  // Reads what is wanted: all of it, or what comes after `start`. `again` is a
  // reading made since the list changed, or may have, under the one before.
  const read = useCallback(
    function read(start: Page<Item> | null, again = false): void {
      refreshDue.current ||= start === null
      newest.current?.abort()
      const controller = new AbortController()
      newest.current = controller
      setIsRead(true)
      // A change of what is wanted always starts a new read, so these hold.
      const { query, pages } = wanted.current
      const askPage = (offset: number) =>
        readPage(getToken, offset, controller.signal, query)
      const toRead = start === null ? pages : pages - held.current.pages
      const kept = start === null && waitedOn.current !== 'search' ? holding.current : null
      void readOn(start, toRead, keyOf, askPage, kept).then((found) => {
        // An aborted read has been replaced by a newer one, or the list has gone.
        if (found === 'aborted') {
          return
        }
        if (!failed(found) && (found.moved || found.missed) && !again) {
          read(null, true)
          return
        }
        newest.current = null
        const asked = waitedOn.current
        waitedOn.current = null
        if (failed(found)) {
          wanted.current = { ...held.current, pages: Math.max(held.current.pages, 1) }
          setReading(null)
          setIsRead(false)
          setFailure({ of: asked === 'more' || asked === 'search' ? asked : 'list', why: found })
          return
        }
        const { list, moved } = found
        held.current = { query, pages: pages - toRead + found.pages }
        wanted.current = held.current
        refreshDue.current = moved
        const onMore =
          moreButton.current !== null && document.activeElement === moreButton.current
        showKeepingFocus(onMore ? countLine.current : heading.current, () => {
          setReading(null)
          setIsRead(false)
          setFailure(null)
          setShown({ ...list, query })
          onList?.(list, asked, onMore)
        })
      })
    },
    [getToken, readPage, keyOf, onList, heading, countLine, moreButton],
  )

  useEffect(() => {
    const readAll = () => {
      read(null)
    }
    readAll()
    const stop = whenVisible(readAll)
    return () => {
      stop()
      newest.current?.abort()
    }
  }, [read, changes])

  const ask = (what: Reading, start: Page<Item> | null): void => {
    waitedOn.current = what
    setReading(what)
    setFailure(null)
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

  /** Keeps an item on the list while words typed in it are not sent, until what this returns is called. */
  const hold = useCallback((key: number): (() => void) => {
    const count = (by: number): void => {
      holding.current.set(key, (holding.current.get(key) ?? 0) + by)
    }
    count(1)
    return () => {
      count(-1)
      if (holding.current.get(key) === 0) {
        holding.current.delete(key)
      }
    }
  }, [])

  return {
    shown,
    reading,
    isRead,
    failure,
    retry,
    more,
    search,
    refresh,
    changed,
    change,
    drop,
    hold,
  }
}

/**
 * `start`, or nothing, with the next `pages` pages after it, or with as many as
 * there are, and with those after them up to the last that holds an item of
 * `kept`, looked for as far as `useListPages` says. An item a page repeats is held
 * once. `moved` is whether a page showed that the list had changed since the one
 * before it, `missed` whether an item of `kept` was on none, and `pages` how many the
 * list was made of.
 */
async function readOn<Item>(
  start: Page<Item> | null,
  pages: number,
  keyOf: (item: Item) => number,
  askPage: (offset: number) => Promise<Outcome<Page<Item> | Refused>>,
  kept: ReadonlyMap<number, unknown> | null,
): Promise<
  Outcome<{ list: Page<Item>; moved: boolean; missed: boolean; pages: number } | Refused>
> {
  let list: Page<Item> = start ?? { items: [], total: 0 }
  let enough = { list, pages }
  let moved = false
  // How many items the list had as the reading began, and how many the last page added.
  let began = 0
  let gained = 0
  const missesOne = (): boolean => {
    const read = new Set(list.items.map(keyOf))
    return kept !== null && [...kept.keys()].some((key) => !read.has(key))
  }
  const readsPast = (): boolean => gained > 0 && list.items.length < began && missesOne()
  for (
    let page = 0;
    page === 0 || (list.items.length < list.total && (page < pages || readsPast()));
    page++
  ) {
    const next = await askPage(list.items.length)
    if (next === 'aborted' || failed(next)) {
      return next
    }
    const known = new Set(list.items.map(keyOf))
    const added = next.items.filter((item) => !known.has(keyOf(item)))
    const followsOn = start !== null || page > 0
    moved ||= followsOn && (next.total !== list.total || added.length < next.items.length)
    list = { items: [...list.items, ...added], total: next.total }
    began = page === 0 ? next.total : began
    gained = added.length
    if (page < pages) {
      enough = { list, pages }
    } else if (added.some((item) => kept?.has(keyOf(item)))) {
      enough = { list, pages: page + 1 }
    }
  }
  return { ...enough, moved, missed: missesOne() }
}
