import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { JobNote } from '../../api/jobNotes.ts'
import type { Mark } from '../../api/marks.ts'
import { jobNoteWith } from '../../test/jobNotes.ts'
import {
  leadWith,
  marksAnswer,
  markWith,
  undoneAnswer,
  updateWith,
} from '../../test/markAnswers.ts'
import { stubFetch } from '../../test/requests.ts'
import { signedIn } from '../../test/signedIn.ts'
import { MarksPanel } from './MarksPanel.tsx'

vi.mock('@clerk/react', () => ({ useAuth: () => ({ getToken: signedIn }) }))

const MARKS: Mark[] = ['Harbour Engineer', 'Tide Clerk', 'Quay Planner'].map((title, place) =>
  markWith({ posting_id: place + 1, lead: leadWith({ posting_id: place + 1, title }) }),
)
const PAGE = 2
const HARBOUR = 'Harbour Engineer, Ottermere Example, Remote'

/**
 * The jobs marked, two to a page, and the note beside each, kept as it is sent. The answer
 * to an undo comes once `undone` has resolved.
 */
function service({ loses = false, marks = MARKS, undone = Promise.resolve() } = {}): string[] {
  const asked: string[] = []
  let note = jobNoteWith()
  stubFetch((url, init) => {
    asked.push(`${init?.method ?? 'GET'} ${url}`)
    if (url.endsWith('/note')) {
      note = init?.method === 'PUT' ? (JSON.parse(String(init.body)) as JobNote) : note
      return loses && init?.method === 'PUT'
        ? Promise.reject(new TypeError('Failed to fetch'))
        : Promise.resolve(Response.json(note))
    }
    if (init?.method === 'DELETE') {
      marks = marks.slice(1)
      return undone.then(undoneAnswer)
    }
    const offset = Number(new URL(url, 'https://example.com').searchParams.get('offset'))
    return marksAnswer(200, { marks: marks.slice(offset, offset + PAGE), total: marks.length })
  })
  return asked
}

let user: ReturnType<typeof userEvent.setup>
const press = (name: string) => user.click(screen.getByRole('button', { name }))
const row = () =>
  within(screen.getByRole('heading', { name: 'Harbour Engineer' }).closest('li') ?? document.body)

async function write() {
  const { rerender } = render(<MarksPanel kind="passed" />)
  await screen.findByText(/^Showing/)
  await press(`Write a note on ${HARBOUR}`)
  await user.selectOptions(await screen.findByLabelText('How well the job fits you'), '2 out of 5')
  return () => {
    rerender(<MarksPanel kind="passed" changes={1} />)
  }
}

beforeEach(() => {
  user = userEvent.setup()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

function heldBack() {
  let letGo = () => {}
  const undone = new Promise<void>((resolve) => {
    letGo = resolve
  })
  return { undone, letGo }
}

describe('writing a note beside a marked job', () => {
  it('says the new fit on the row at once, and that the note is saved', async () => {
    const asked = service()
    await write()
    await press(`Save: your note on ${HARBOUR}`)

    expect(await row().findByText(/Your fit 2 out of 5/, { selector: 'span' })).toBeVisible()
    expect(screen.getAllByRole('status')[0]).toHaveTextContent('Note saved')
    expect(screen.getByRole('button', { name: `Close your note on ${HARBOUR}` })).toHaveFocus()
    expect(asked.filter((one) => one.startsWith('GET /api/marks'))).toHaveLength(1)
  })

  it('takes no mark back while words beside the job are not saved, and says why', async () => {
    const asked = service()
    await write()
    await press(`Undo the mark on ${HARBOUR}`)

    const says =
      'What you typed beside this job is not saved. Save it, cancel it or take it out first.'
    expect(row().getByText(says)).toBeVisible()
    expect(screen.getByLabelText('How well the job fits you')).toHaveValue('2')
    expect(asked.some((one) => one.startsWith('DELETE'))).toBe(false)

    await press(`Cancel: your note on ${HARBOUR}`)
    expect(row().queryByText(says)).toBeNull()
    await press(`Undo the mark on ${HARBOUR}`)
    await waitFor(() => {
      expect(screen.queryByRole('heading', { name: 'Harbour Engineer' })).toBeNull()
    })
  })

  it('has Show more read the whole list again after a save that may have been made', async () => {
    const asked = service({ loses: true })
    await write()
    await press(`Save: your note on ${HARBOUR}`)
    await screen.findByText(/^Could not tell whether your note was saved/)
    await user.click(screen.getByRole('button', { name: /^Show more/ }))

    expect(await screen.findByRole('heading', { name: 'Quay Planner' })).toBeVisible()
    const lists = asked.filter((one) => one.startsWith('GET /api/marks'))
    expect(lists.map((one) => /offset=(\d+)/.exec(one)?.[1])).toEqual(['0', '0', '2'])
  })

  it('keeps the words when the mark is taken back in another tab, until they are saved', async () => {
    service()
    const readAgain = await write()
    await fetch('/api/marks/1', { method: 'DELETE' })
    readAgain()

    expect(await row().findByText(/^This job is not in this list any more/)).toBeVisible()
    expect(screen.getByLabelText('How well the job fits you')).toHaveValue('2')
    expect(screen.getByText('Showing 2 of 2.')).toBeVisible()

    await press(`Save: your note on ${HARBOUR}`)
    await waitFor(() => {
      expect(screen.queryByRole('heading', { name: 'Harbour Engineer' })).toBeNull()
    })
  })
  it('keeps the words typed while the mark is being taken back, and lets the job go with them', async () => {
    const { undone, letGo } = heldBack()
    service({ undone })
    render(<MarksPanel kind="passed" />)
    await screen.findByText('Showing 2 of 3.')
    await press(`Write a note on ${HARBOUR}`)
    const why = await screen.findByLabelText('Why you are still weighing it')
    await press(`Undo the mark on ${HARBOUR}`)
    await user.type(why, 'The com')
    letGo()

    expect(await row().findByText(/^This job is not in this list any more/)).toBeVisible()
    expect(why).toHaveValue('The com')
    expect(why).toHaveFocus()
    expect(screen.getAllByRole('status')[0]).toHaveTextContent('Undone')
    expect(screen.getByText('Showing 2 of 2.')).toBeVisible()

    await press(`Cancel: your note on ${HARBOUR}`)
    await waitFor(() => {
      expect(screen.queryByRole('heading', { name: 'Harbour Engineer' })).toBeNull()
    })
  })

  it('closes the question on the updates of a job that stays, and puts focus on its title', async () => {
    const { undone, letGo } = heldBack()
    const marks = MARKS.map((mark) => ({ ...mark, kind: 'applied' as const, updates: [updateWith()] }))
    service({ undone, marks })
    render(<MarksPanel kind="applied" />)
    await screen.findByText('Showing 2 of 3.')
    await press(`Write a note on ${HARBOUR}`)
    const why = await screen.findByLabelText('Why you are still weighing it')
    await press(`Undo the mark on ${HARBOUR}`)
    const undoIt = `Undo it: the mark on ${HARBOUR}`
    await press(undoIt)
    await user.type(why, 'The com')
    screen.getByRole('button', { name: undoIt }).focus()
    letGo()

    expect(await row().findByText(/^This job is not in this list any more/)).toBeVisible()
    expect(why).toHaveValue('The com')
    expect(screen.queryByRole('button', { name: undoIt })).toBeNull()
    expect(row().getByRole('heading', { name: 'Harbour Engineer' })).toHaveFocus()
  })
})
