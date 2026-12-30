import { act } from '@testing-library/react'
import { vi } from 'vitest'
import type { Update, UpdateToWrite } from '../api/applicationUpdates.ts'
import type { Mark } from '../api/marks.ts'
import {
  MAX_UPDATES,
  marksAnswer,
  newerMark,
  standingAnswer,
  TOO_MANY,
  undoneAnswer,
  undoRefused,
} from './markAnswers.ts'

const PAGE = 2

/**
 * The marks routes over `marks`, two to a page, with the updates on them. They keep
 * what they are sent, as the backend does, list the marks of the kind asked for and the
 * updates in its order, and answer a 404 for a mark or an update that is not kept and a
 * 409 for an update past the most there can be. They check no body, so a test of a
 * refused field uses `refuse`. A new update is the last written. `fail` answers the
 * next request a 500 and `refuse` answers it what it is given, with nothing changed;
 * `lose` makes the next change and answers it a 500 all the same; `hold` keeps the next
 * waiting until the function it gives is called. How a lead stands is read from the
 * same marks, and `loseStanding` answers the next such read a 500. An undo has to name
 * the mark there is by when it was made, or it is refused, where the backend takes one
 * that names none; `asked` lists the requests, without `/api/marks` and without when an
 * undo's mark was made, and `sent` the updates written.
 */
export function marksService(marks: Mark[]) {
  let kept = marks
  let refusal: [number, { detail: string }] | null = null
  let losing = false
  let losingStanding = false
  let holding: Promise<void> | null = null
  let nextUpdate = 100
  const asked: string[] = []
  const sent: unknown[] = []

  function keepUpdates(postingId: number, edit: (updates: Update[]) => Update[]): void {
    kept = kept.map((mark) =>
      mark.posting_id === postingId
        ? { ...mark, updates: edit(mark.updates).toSorted(latestFirst) }
        : mark,
    )
  }

  function answer(url: URL, init?: RequestInit): Promise<Response> {
    const method = init?.method ?? 'GET'
    if (url.pathname.endsWith('/standing')) {
      const mark = kept.find((one) => url.pathname === `/api/leads/${one.posting_id}/standing`)
      const lost = losingStanding
      losingStanding = false
      return lost ? marksAnswer(500, { detail: 'down' }) : standingAnswer({ mark: mark ?? null })
    }
    if (method === 'GET') {
      const offset = Number(url.searchParams.get('offset'))
      const listed = kept.filter((mark) => mark.kind === url.searchParams.get('kind'))
      return marksAnswer(200, { marks: listed.slice(offset, offset + PAGE), total: listed.length })
    }
    const [postingId = 0, updateId = 0] = (url.pathname.match(/\d+/g) ?? []).map(Number)
    const mark = kept.find((one) => one.posting_id === postingId)
    if (method === 'DELETE' && !url.pathname.includes('/updates')) {
      if (mark === undefined) {
        return marksAnswer(404, { detail: 'no such mark' })
      }
      if (url.searchParams.get('marked_at') !== mark.marked_at) {
        return newerMark(mark.kind)
      }
      const updates = mark.updates.length
      if (updates > Number(url.searchParams.get('losing'))) {
        return undoRefused(updates)
      }
      kept = kept.filter((one) => one !== mark)
      return undoneAnswer()
    }
    const says = method === 'DELETE' ? null : (JSON.parse(String(init?.body)) as UpdateToWrite)
    if (says !== null) {
      sent.push(says)
    }
    if (mark?.kind !== 'applied') {
      return marksAnswer(404, { detail: 'no such mark' })
    }
    const there = mark.updates.find((one) => one.id === updateId)
    if (method !== 'POST' && there === undefined) {
      return marksAnswer(404, { detail: 'no such update' })
    }
    if (says === null) {
      keepUpdates(postingId, (updates) => updates.filter((one) => one !== there))
      return undoneAnswer()
    }
    if (method === 'POST' && mark.updates.length >= MAX_UPDATES) {
      return marksAnswer(409, { detail: TOO_MANY })
    }
    const made: Update = {
      id: nextUpdate,
      written_at: `2026-12-19T12:00:00.${nextUpdate}Z`,
      ...there,
      ...says,
      note: says.note ?? null,
    }
    nextUpdate += 1
    keepUpdates(postingId, (updates) => [made, ...updates.filter((one) => one.id !== made.id)])
    return marksAnswer(method === 'POST' ? 201 : 200, made)
  }

  vi.stubGlobal('fetch', async (address: string, init?: RequestInit) => {
    asked.push(`${init?.method ?? 'GET'} ${withoutTime(address).replace('/api/marks', '')}`)
    const refused = refusal
    refusal = null
    const lost = losing
    losing = false
    const wait = holding
    holding = null
    // Worked out before the wait, so a held answer says how things stood when it was
    // asked for.
    const answered =
      refused === null
        ? answer(new URL(address, 'https://example.com'), init)
        : marksAnswer(...refused)
    await wait
    return lost ? marksAnswer(500, { detail: 'down' }) : answered
  })

  return {
    asked,
    sent,
    /** Puts updates on an application as another tab would. */
    update: (postingId: number, updates: Update[]) => {
      keepUpdates(postingId, () => updates)
    },
    add: (mark: Mark) => {
      kept = [mark, ...kept]
    },
    remove: (postingId: number) => {
      kept = kept.filter((mark) => mark.posting_id !== postingId)
    },
    fail: () => {
      refusal = [500, { detail: 'down' }]
    },
    lose: () => {
      losing = true
    },
    loseStanding: () => {
      losingStanding = true
    },
    refuse: (status: number, body: { detail: string }) => {
      refusal = [status, body]
    },
    hold: () => {
      let go: () => void = () => {}
      holding = new Promise((resolve) => {
        go = resolve
      })
      return () => {
        go()
      }
    },
  }
}

/** The backend's LATEST_FIRST, in its marks/updates.py: by day, when written, and number. */
function latestFirst(one: Update, other: Update): number {
  return (
    Date.parse(other.happened_on) - Date.parse(one.happened_on) ||
    Date.parse(other.written_at) - Date.parse(one.written_at) ||
    other.id - one.id
  )
}

function withoutTime(address: string): string {
  const [path = '', query] = address.split('?')
  const said = new URLSearchParams(query)
  said.delete('marked_at')
  return said.size === 0 ? path : `${path}?${said}`
}

/** Lets settled requests reach the component before the page is read. */
export async function settle(): Promise<void> {
  await act(() => new Promise((resolve) => setTimeout(resolve, 0)))
}

/** Brings the page back into view, which has the lists on it read again. */
export function comeBack(): void {
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
  act(() => {
    document.dispatchEvent(new Event('visibilitychange'))
  })
}
