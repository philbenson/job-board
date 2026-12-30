import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Mark } from '../../api/marks.ts'
import {
  briefAnswer,
  briefOfJobWith,
  stubBriefService,
  writtenBriefWith,
} from '../../test/briefAnswers.ts'
import {
  leadWith,
  marksAnswer,
  markWith,
  undoneAnswer,
  updateWith,
} from '../../test/markAnswers.ts'
import { MarksPanel } from './MarksPanel.tsx'

// Clerk replaced by a stand-in that hands out a session token, so no test
// reaches Clerk's servers.
const clerk = vi.hoisted(() => ({
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken: clerk.getToken }),
}))

const HARBOUR = markWith()
const TIDE = markWith({ lead: leadWith({ posting_id: 8, title: 'Tide Clerk' }), has_brief: true })
const OF_HARBOUR = 'Harbour Engineer, Ottermere Example, Remote'
const OF_TIDE = 'Tide Clerk, Ottermere Example, Remote'

const later = (milliseconds: number) => act(() => vi.advanceTimersByTimeAsync(milliseconds))

async function mount(
  kind: Mark['kind'],
  end = briefOfJobWith({ brief: writtenBriefWith(), left: 9 }),
  marks = [HARBOUR, TIDE],
) {
  let kept = marks.map((mark) => ({ ...mark, kind }))
  const service = stubBriefService({
    read: [() => briefAnswer(200, briefOfJobWith()), () => briefAnswer(200, end)],
    write: [() => briefAnswer(202, briefOfJobWith({ running: true, last_asked: 12, left: 9 }))],
    others: (url, init) => {
      if (init?.method === 'DELETE') {
        kept = kept.filter((mark) => !url.startsWith(`/api/marks/${mark.posting_id}`))
        return undoneAnswer()
      }
      return marksAnswer(200, { marks: kept, total: kept.length })
    },
  })
  const onWritingEnded = vi.fn<() => void>()
  render(<MarksPanel kind={kind} onWritingEnded={onWritingEnded} />)
  await later(0)
  return { ...service, onWritingEnded }
}

const button = (name: string | RegExp) => screen.getByRole('button', { name })

async function press(name: string | RegExp) {
  button(name).focus()
  fireEvent.click(button(name))
  await later(0)
}

describe('the briefs in the lists of marked jobs', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    clerk.getToken.mockResolvedValue('header.payload.signature')
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('has one written about a job applied to, and shows it below, under its heading', async () => {
    const { asked, onWritingEnded } = await mount('applied')
    expect(button(`Show the brief about ${OF_TIDE}`)).toBeVisible()
    await press(`Write a brief about ${OF_HARBOUR}`)
    await press(/^Write it now/)
    await later(2_000)

    const [job] = screen.getAllByRole('listitem')
    expect(within(job!).getByRole('heading', { level: 4 })).toHaveTextContent('Brief about this job')
    expect(job).toHaveTextContent('You would keep the harbour cranes running.')
    expect(asked).toEqual(['GET 7/brief', 'POST 7/brief', 'GET 7/brief'])
    expect(onWritingEnded).toHaveBeenCalledOnce()
  })

  it('offers none about a job passed on', async () => {
    await mount('passed')

    expect(button(`Undo the mark on ${OF_HARBOUR}`)).toBeVisible()
    expect(screen.queryByRole('button', { name: /brief/i })).not.toBeInTheDocument()
  })

  it.each([
    ['status', briefOfJobWith({ brief: writtenBriefWith(), left: 9 }), 'Undone', `Undone. ${OF_HARBOUR}: its brief is written, and is kept with the job.`],
    ['alert', briefOfJobWith({ failure: 'declined', last_asked: 12, left: 9 }), '', `${OF_HARBOUR}: Your brief was not written. The model declined to reply.`],
  ])('says by its name in the %s line what became of one whose job was taken back, until the next change', async (role, end, before, said) => {
    await mount('applied', end)
    await press(`Write a brief about ${OF_HARBOUR}`)
    await press(/^Write it now/)
    await press(`Undo the mark on ${OF_HARBOUR}`)
    const line = screen.getByRole(role)
    expect(line).toHaveTextContent(before)
    expect(screen.getByRole('heading', { level: 3, name: 'Tide Clerk' })).toHaveFocus()

    await later(2_000)
    expect(line).toHaveTextContent(said)

    await press(`Undo the mark on ${OF_TIDE}`)
    expect(line).not.toHaveTextContent('brief')
  })

  it('forgets what it said of a brief once the person changes an update', async () => {
    await mount('applied', undefined, [HARBOUR, { ...TIDE, updates: [updateWith()] }])
    await press(`Write a brief about ${OF_HARBOUR}`)
    await press(/^Write it now/)
    await press(`Close the brief about ${OF_HARBOUR}`)
    await later(2_000)
    const [line] = screen.getAllByRole('status')
    expect(line).toHaveTextContent(`${OF_HARBOUR}: its brief is written`)

    await press(/^Remove .*Tide Clerk/)
    await press(/^Remove it/)

    expect(line).toHaveTextContent(/^Removed$/)
  })
})
