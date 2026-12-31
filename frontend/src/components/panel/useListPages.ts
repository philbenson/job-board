import { useAuth } from '@clerk/react'
import { type RefObject, useCallback, useEffect, useRef, useState } from 'react'
import { failed, type GetToken, type NoAnswer, type Outcome, type Refused } from '../../api/request.ts'
import { showKeepingFocus } from '../controls/showKeepingFocus.ts'
import { grouped } from '../wording/textAndNumbers.ts'
import { whenVisible } from './whenVisible.ts'

/** Some of a list, from its start, and how many it holds in all. */
export type Page<Item> = { items: Item[]; total: number }

/** An item kept on the page that the service's list no longer has, and its place there. */
type Stray<Item> = { item: Item; at: number }

export function countText({ items, total }: Page<unknown>): string {
  return `Showing ${grouped(items.length)} of ${grouped(total)}`
}

/**
 * What to say once the next page has joined the list. When all are shown and "Show
 * more" held focus (`onMore`), that is nothing: the button has gone, and focus is on
 * the count, which a screen reader reads out.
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

export type ReadFailure = { of: 'list' | 'more' | 'search'; why: NoAnswer | Refused }

/** What the person is waiting on. A refresh of the page's own keeps quiet. */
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
 * A list read a page at a time: on mount, again each time the page comes back into view
 * or `changes` does, its next page when asked, and what another query finds when
 * searched. A list already shown stays until a new one replaces it, and after a search
 * that fails it is still the one there for the reads that follow.
 *
 * Only the newest read is ever shown. A refresh reads as many pages as are shown, and
 * the one being waited on, so it never shortens the list under the person.
 *
 * The next page joins the list only while the list shown is still the service's, as far
 * as this can tell. After a refresh that failed or was given up, or a change the caller
 * tells of, the whole list is read again instead: what was added at its start would be
 * missing, and what was taken off it would stay. The whole list is also read again,
 * once, when a page shows that the list changed since the page before it, by another
 * total or by an item of that page: some other item may then have moved the other way,
 * and be on neither page. When the list changes under that reading too, what came is
 * shown, and the next page asked for reads the whole list.
 *
 * An item whose form holds words not sent yet has to stay on the page, or the words are
 * gone. Other items may move it past the pages shown, so a refresh reads on until it
 * has every item that the panel named through `hold`, and shows the pages up to the
 * last of them. An item it does not find may have moved to a page already read, as one
 * item left the list and another joined it, which no total shows. The list is then read
 * once more. Past the pages shown, a reading asks for no more items than the list had as it
 * began, and stops at a page that adds none: a list that changes meanwhile might otherwise
 * be read without end.
 *
 * An item that neither reading finds has left the list. If its form only stands open, it
 * leaves the page too. If words typed in it are not sent, it stays in its place: it is
 * among `rows` and not in `shown`, so that nothing counts it, and `isGone` tells it apart.
 * A later refresh looks for it once and not twice. Once its words are sent or let go, the
 * list is read again without it.
 *
 * `readPage`, `keyOf` and `onList` must keep their identity between renders. `onList`
 * is called with each list as it is shown, and told what the person was waiting on and
 * whether "Show more" held focus.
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
  const [shown, setShown] = useState<
    (Page<Item> & { query: Query; strays: Stray<Item>[] }) | null
  >(null)
  const [reading, setReading] = useState<Reading>('first')
  const [failure, setFailure] = useState<ReadFailure | null>(null)
  // Whether a read is under way, one that `reading` keeps quiet about too.
  const [isRead, setIsRead] = useState(true)
  const newest = useRef<AbortController | null>(null)
  // `reading`, for a read to look at when it ends.
  const waitedOn = useRef<Reading>('first')
  // The query of the list shown and how many of its pages are, then those of the list
  // asked for. No control or item that is held is meant.
  const held = useRef({ query: firstQuery, pages: 0 })
  const wanted = useRef({ query: firstQuery, pages: 1 })
  // Whether the service's list may be another than the one shown.
  const refreshDue = useRef(false)
  // The items that a refresh looks for, by how many of their forms ask it, and those of
  // them with words not sent yet.
  const holding = useRef(new Map<number, number>())
  const typedIn = useRef(new Map<number, number>())
  // Those with words that the list shown does not have.
  const gone = useRef<ReadonlySet<number>>(new Set())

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
      // A search looks for no item that holds words: the person asked for another list.
      const kept = start === null && waitedOn.current !== 'search' ? holding.current : null
      void readOn(start, toRead, keyOf, askPage, kept).then((found) => {
        // An aborted read has been replaced by a newer one, or the list has gone.
        if (found === 'aborted') {
          return
        }
        const lost = !failed(found) && found.missed.some((key) => !gone.current.has(key))
        if (!failed(found) && (found.moved || lost) && !again) {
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
        const has = new Set(list.items.map(keyOf))
        const staying = asked === 'search' ? [] : [...typedIn.current.keys()]
        const nowGone = new Set(staying.filter((key) => !has.has(key)))
        gone.current = nowGone
        const onMore =
          moreButton.current !== null && document.activeElement === moreButton.current
        showKeepingFocus(onMore ? countLine.current : heading.current, () => {
          setReading(null)
          setIsRead(false)
          setFailure(null)
          setShown((before) => ({
            ...list,
            query,
            strays: straysAmong(rowsOf(before), (item) => nowGone.has(keyOf(item))),
          }))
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

  useEffect(
    () => () => {
      // The forms let go of their words as the whole list leaves the page, after this.
      gone.current = new Set()
    },
    [],
  )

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

  /** In place of any read under way. */
  const search = (query: Query): void => {
    wanted.current = { query, pages: 1 }
    ask('search', null)
  }

  /** For a reading on the panel's own account, as when the page comes back into view. */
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
          strays: page.strays.map(({ item, at }) => ({
            item: keyOf(item) === key ? edit(item) : item,
            at,
          })),
        },
    )
    if (newest.current !== null) {
      read(null)
    }
  }

  /**
   * Takes an item the service has let go off the list, and reads the list
   * again: a read sent before that may still hold it. One with words not sent
   * stays in its place, as when a read does not find it. One that had stayed
   * so was no longer counted, and is not taken from the count again.
   */
  const drop = (key: number): void => {
    const stays = typedIn.current.has(key)
    if (stays) {
      gone.current = new Set(gone.current).add(key)
    }
    const nowGone = gone.current
    setShown((page) => {
      if (page === null) {
        return null
      }
      const isAnother = (item: Item) => keyOf(item) !== key
      const items = page.items.filter(isAnother)
      const rowsLeft = stays ? rowsOf(page) : rowsOf(page).filter(isAnother)
      return {
        ...page,
        items,
        total: page.total - (page.items.length - items.length),
        strays: straysAmong(rowsLeft, (item) => nowGone.has(keyOf(item))),
      }
    })
    read(null)
  }

  /**
   * Keeps an item on the page, until what this returns is called. `words` is whether some
   * typed in it are not sent: a form that only stands open keeps it while the list has it.
   */
  const hold = useCallback(
    (key: number, words = true): (() => void) => {
      const letGo = countIn(holding.current, key)
      const letWordsGo = words ? countIn(typedIn.current, key) : null
      return () => {
        letGo()
        letWordsGo?.()
        if (gone.current.has(key) && !typedIn.current.has(key)) {
          read(null)
        }
      }
    },
    [read],
  )

  return {
    shown,
    /** The items to show: those of the list, with those that `isGone` tells in their places. */
    rows: rowsOf(shown),
    isGone: (key: number): boolean =>
      shown?.strays.some(({ item }) => keyOf(item) === key) ?? false,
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

function rowsOf<Item>(page: { items: Item[]; strays: Stray<Item>[] } | null): Item[] {
  const rows = [...(page?.items ?? [])]
  page?.strays.forEach(({ item, at }) => rows.splice(at, 0, item))
  return rows
}

/** Those of `rows` that `isStray` tells, each with its place there. */
function straysAmong<Item>(rows: Item[], isStray: (item: Item) => boolean): Stray<Item>[] {
  return rows.map((item, at) => ({ item, at })).filter(({ item }) => isStray(item))
}

/** Counts one more of `key`, until what it returns is called. */
function countIn(counts: Map<number, number>, key: number): () => void {
  counts.set(key, (counts.get(key) ?? 0) + 1)
  return () => {
    const left = (counts.get(key) ?? 0) - 1
    if (left > 0) {
      counts.set(key, left)
    } else {
      counts.delete(key)
    }
  }
}

/**
 * Resolves to the list of `start`, or an empty one, with the next `pages` pages after
 * it, or as many as there are. The pages after those join it too, up to the last that
 * holds an item of `kept`, which is looked for as far as `useListPages` says. An item
 * that a page repeats is in the list once. `moved` is whether a page showed that the
 * list had changed since the one before it, `missed` the items of `kept` that were on
 * none, and `pages` how many the list was made of.
 */
async function readOn<Item>(
  start: Page<Item> | null,
  pages: number,
  keyOf: (item: Item) => number,
  askPage: (offset: number) => Promise<Outcome<Page<Item> | Refused>>,
  kept: ReadonlyMap<number, unknown> | null,
): Promise<
  Outcome<{ list: Page<Item>; moved: boolean; missed: number[]; pages: number } | Refused>
> {
  let list: Page<Item> = start ?? { items: [], total: 0 }
  let enough = { list, pages }
  let moved = false
  // How many items the list had as the reading began, and how many the last page added.
  let began = 0
  let gained = 0
  const missing = (): number[] => {
    const read = new Set(list.items.map(keyOf))
    return [...(kept?.keys() ?? [])].filter((key) => !read.has(key))
  }
  const readsPast = (): boolean =>
    gained > 0 && list.items.length < began && missing().length > 0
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
  return { ...enough, moved, missed: missing() }
}
