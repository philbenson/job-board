import { act } from '@testing-library/react'
import { vi } from 'vitest'
import type { Update, UpdateToWrite } from '../api/applicationUpdates.ts'
import type { Mark } from '../api/marks.ts'
import { marksAnswer, newerMark, standingAnswer, undoneAnswer, undoRefused } from './markAnswers.ts'

const PAGE = 2

/**
 * The marks routes over `marks`, two to a page, with the updates on them. They
 * keep what they are sent, as the backend does, and a new update is the last
 * written. `fail` answers the next request a 500 and `refuse` answers it what
 * it is given, with nothing changed; `lose` makes the next change and answers it
 * a 500 all the same; `hold` keeps the next waiting until the function it gives
 * is called. How a lead stands is read from the same marks, and `loseStanding`
 * answers the next such read a 500. An undo has to name the mark there is by when
 * it was made, or it is refused, so `asked` leaves that out of each undo's address.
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
      mark.posting_id === postingId ? { ...mark, updates: edit(mark.updates) } : mark,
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
      return marksAnswer(200, { marks: kept.slice(offset, offset + PAGE), total: kept.length })
    }
    const [postingId = 0, updateId = 0] = (url.pathname.match(/\d+/g) ?? []).map(Number)
    if (method === 'DELETE') {
      if (updateId === 0) {
        const mark = kept.find((one) => one.posting_id === postingId)
        if (mark !== undefined && url.searchParams.get('marked_at') !== mark.marked_at) {
          return newerMark(mark.kind)
        }
        const updates = mark?.updates.length ?? 0
        if (updates > Number(url.searchParams.get('losing'))) {
          return undoRefused(updates)
        }
        kept = kept.filter((mark) => mark.posting_id !== postingId)
      } else {
        keepUpdates(postingId, (updates) => updates.filter((one) => one.id !== updateId))
      }
      return undoneAnswer()
    }
    const says = JSON.parse(String(init?.body)) as UpdateToWrite
    sent.push(says)
    const before = kept.find((mark) => mark.posting_id === postingId)?.updates ?? []
    const made: Update = {
      id: nextUpdate,
      written_at: `2026-12-19T12:00:00.${nextUpdate}Z`,
      ...before.find((one) => one.id === updateId),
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
    // Worked out before the wait, so a held answer is the service's of then.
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
