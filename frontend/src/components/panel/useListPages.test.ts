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
