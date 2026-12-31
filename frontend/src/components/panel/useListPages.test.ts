import { act, renderHook, waitFor } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { signedIn } from '../../test/signedIn.ts'
import { type ReadPage, useListPages } from './useListPages.ts'

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken: signedIn }),
}))

const keyOf = (item: number): number => item
const REFS = {
  heading: { current: null },
  countLine: { current: null },
  moreButton: { current: null },
}

/** More than any refresh below may ask for: one that reads on without end fails here. */
const TOO_MANY = 40

/**
 * A list of six, two to a page, with its first page shown, or its first two.
 * `changes` makes the list another before each request after the first of a refresh.
 */
async function open(changes: (list: number[], request: number) => number[], pages = 1) {
  let list = [1, 2, 3, 4, 5, 6]
  let refreshing = false
  const asked: number[] = []
  const readPage: ReadPage<number, null> = (_getToken, offset) => {
    if (refreshing) {
      list = asked.length === 0 ? list : changes(list, asked.length)
      asked.push(offset)
    }
    return Promise.resolve(
      asked.length > TOO_MANY
        ? 'not-sent'
        : { items: list.slice(offset, offset + 2), total: list.length },
    )
  }
  const { result } = renderHook(() => useListPages(readPage, keyOf, 0, REFS, null))
  await waitFor(() => {
    expect(result.current.isRead).toBe(false)
  })
  if (pages === 2) {
    act(() => {
      result.current.more()
    })
    await waitFor(() => {
      expect(result.current.shown?.items).toEqual([1, 2, 3, 4])
    })
  }
  return {
    asked,
    panel: () => result.current,
    /** Reads the list again, with words kept for `item`. */
    refresh: async (item: number) => {
      refreshing = true
      act(() => {
        result.current.hold(item)
        result.current.refresh()
      })
      await waitFor(() => {
        expect(result.current.isRead).toBe(false)
      })
    },
  }
}

describe('a refresh that looks for an item with words kept for it', () => {
  it('reads the list twice and no more for one that is gone, and makes the list no longer', async () => {
    const { asked, panel, refresh } = await open((list) => list)

    await refresh(9)

    expect(asked).toEqual([0, 2, 4, 0, 2, 4])
    expect(panel().shown?.items).toEqual([1, 2])
    expect(panel().failure).toBeNull()
  })

  it.each<[string, (list: number[], request: number) => number[], number[], number[]]>([
    [
      'gains an item above the place read',
      (list, request) => (request === 1 ? [10, ...list] : list),
      [0, 2, 3, 4, 5, 0, 2, 4, 6],
      [10, 1],
    ],
    [
      'gains an item above the place read as another leaves it',
      (list, request) => (request === 1 ? [10, ...list.slice(0, -1)] : list),
      [0, 2, 3, 4, 5, 0, 2, 4],
      [10, 1],
    ],
    [
      'gains an item above the place read at every request',
      (list, request) => [10 * request, ...list],
      [0, 2, 3, 0, 2, 3],
      [30, 20],
    ],
    [
      'grows at its end as fast as it is read',
      (list, request) => [...list, 10 * request, 10 * request + 1],
      [0, 2, 4, 0, 2, 4, 6, 8, 10],
      [1, 2],
    ],
  ])('reads the list a second time and no more when it %s', async (_name, changes, offsets, shown) => {
    const { asked, panel, refresh } = await open(changes)

    await refresh(9)

    expect(asked).toEqual(offsets)
    expect(panel().shown?.items).toEqual(shown)
    expect(panel().failure).toBeNull()
  })

  it('finds one that a new item has moved past the pages shown', async () => {
    const { panel, refresh } = await open((list, request) =>
      request === 1 ? [10, ...list] : list,
    )

    await refresh(2)
    expect(panel().shown?.items).toEqual([1, 2])

    await refresh(6)
    expect(panel().shown?.items).toEqual([10, 1, 2, 3, 4, 5, 6])
  })

  it('reads the list a second time for one that a change of the same total moved between two pages', async () => {
    const { asked, panel, refresh } = await open(
      (list, request) => (request === 1 ? [...list.slice(1), 7] : list),
      2,
    )

    await refresh(3)

    expect(asked).toEqual([0, 2, 4, 0, 2])
    expect(panel().shown?.items).toEqual([2, 3, 4, 5])
  })
})

describe('an item with words not saved that the list no longer has', () => {
  /** The list with its first page shown and words typed in the second item, which then leaves. */
  async function loseTheSecond(words = true) {
    let list = [1, 2, 3, 4, 5, 6]
    const asked: number[] = []
    const readPage: ReadPage<number, null> = (_getToken, offset) => {
      asked.push(offset)
      return Promise.resolve({ items: list.slice(offset, offset + 2), total: list.length })
    }
    const { result, unmount } = renderHook(() => useListPages(readPage, keyOf, 0, REFS, null))
    const settled = () =>
      waitFor(() => {
        expect(result.current.isRead).toBe(false)
      })
    await settled()
    let letGo = () => {}
    const readAfter = async (change: () => void): Promise<number[]> => {
      asked.length = 0
      act(change)
      await settled()
      return [...asked]
    }
    const refreshedWith = (now: number[]) =>
      readAfter(() => {
        list = now
        result.current.refresh()
      })
    act(() => {
      letGo = result.current.hold(2, words)
    })
    await refreshedWith([1, 3, 4, 5, 6])
    return { panel: () => result.current, readAfter, refreshedWith, letGo, unmount, asked }
  }

  it('stays in its place, told apart, and is not counted', async () => {
    const { panel } = await loseTheSecond()

    expect(panel().rows).toEqual([1, 2, 3])
    expect(panel().isGone(2)).toBe(true)
    expect(panel().isGone(3)).toBe(false)
    expect(panel().shown).toMatchObject({ items: [1, 3], total: 5 })
  })

  it('stays in its place too, before any reading answers, when the panel itself takes it off', async () => {
    const { panel, refreshedWith } = await loseTheSecond()
    await refreshedWith([2, 1, 3, 4, 5, 6])
    expect(panel().isGone(2)).toBe(false)

    act(() => {
      panel().drop(2)
    })
    expect(panel().rows).toEqual([2, 1])
    expect(panel().isGone(2)).toBe(true)
    expect(panel().shown?.total).toBe(5)
  })

  it('leaves, and is not counted twice, when it is taken off again with its words let go', async () => {
    const { panel, letGo } = await loseTheSecond()

    act(() => {
      letGo()
      panel().drop(2)
    })
    expect(panel().shown?.total).toBe(5)
    expect(panel().rows).toEqual([1, 3])
  })

  it('stays above the item it stood above when the one before it is taken off', async () => {
    const { panel } = await loseTheSecond()

    act(() => {
      panel().drop(1)
    })
    expect(panel().rows).toEqual([2, 3])
    expect(panel().shown?.total).toBe(4)
  })

  it('has each later refresh read the list once', async () => {
    const { panel, refreshedWith } = await loseTheSecond()

    expect(await refreshedWith([1, 3, 4, 5, 6])).toEqual([0, 2, 4])
    expect(panel().rows).toEqual([1, 2, 3])
  })

  it('moves the next page asked for by nothing', async () => {
    const { panel, readAfter } = await loseTheSecond()

    const asked = await readAfter(() => {
      panel().more()
    })
    expect(asked).toEqual([2])
    expect(panel().rows).toEqual([1, 2, 3, 4, 5])
  })

  it('is shown once, as any other, when the list has it again', async () => {
    const { panel, refreshedWith } = await loseTheSecond()

    await refreshedWith([1, 3, 4, 2])
    expect(panel().rows).toEqual([1, 3, 4, 2])
    expect(panel().isGone(2)).toBe(false)
  })

  it('shows what a change has left of it', async () => {
    const { panel } = await loseTheSecond()

    act(() => {
      panel().change(2, () => 20)
    })
    expect(panel().rows).toEqual([1, 20, 3])
  })

  it('goes once the words are saved or let go', async () => {
    const { panel, readAfter, letGo } = await loseTheSecond()

    expect(await readAfter(letGo)).toEqual([0])
    expect(panel().rows).toEqual([1, 3])
  })

  it('goes at once when nothing is typed in the form that stands open', async () => {
    const { panel } = await loseTheSecond(false)

    expect(panel().rows).toEqual([1, 3])
  })

  it('has nothing read as the whole list leaves the page', async () => {
    const { asked, letGo, unmount } = await loseTheSecond()

    asked.length = 0
    unmount()
    letGo()
    expect(asked).toEqual([])
  })
})
