import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Mark } from '../../api/marks.ts'
import { leadWith, marksAnswer, markWith, undoneAnswer } from '../../test/markAnswers.ts'
import {
  resumeAnswer,
  resumeOfJobWith,
  stubResumeService,
  writtenResumeWith,
} from '../../test/resumeAnswers.ts'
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
const TIDE = markWith({ lead: leadWith({ posting_id: 8, title: 'Tide Clerk' }), has_resume: true })
const OF_HARBOUR = 'Harbour Engineer, Ottermere Example, Remote'
const OF_TIDE = 'Tide Clerk, Ottermere Example, Remote'

const later = (milliseconds: number) => act(() => vi.advanceTimersByTimeAsync(milliseconds))

async function mount(kind: Mark['kind']) {
  let kept = [HARBOUR, TIDE].map((mark) => ({ ...mark, kind }))
  const service = stubResumeService({
    read: [
      () => resumeAnswer(200, resumeOfJobWith()),
      () => resumeAnswer(200, resumeOfJobWith({ resume: writtenResumeWith(), left: 9 })),
    ],
    write: [() => resumeAnswer(202, resumeOfJobWith({ running: true, last_asked: 21, left: 9 }))],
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

describe('the tailored resumes in the lists of marked jobs', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    clerk.getToken.mockResolvedValue('header.payload.signature')
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('has one written for a job applied to, and shows it below, under its heading', async () => {
    const { asked, onWritingEnded } = await mount('applied')
    expect(button(`Show the tailored resume for ${OF_TIDE}`)).toBeVisible()
    await press(`Tailor my resume for ${OF_HARBOUR}`)
    await press(/^Write it now/)
    await later(2_000)

    const [job] = screen.getAllByRole('listitem')
    expect(within(job!).getByRole('heading', { level: 4 })).toHaveTextContent(
      'Your resume, tailored for this job',
    )
    expect(job).toHaveTextContent('Ran a crane scheduler in Go for eight ports')
    expect(asked).toEqual(['GET 7/resume', 'POST 7/resume', 'GET 7/resume'])
    expect(onWritingEnded).toHaveBeenCalledOnce()
  })

  it('offers none for a job passed on', async () => {
    await mount('passed')

    expect(button(`Undo the mark on ${OF_HARBOUR}`)).toBeVisible()
    expect(screen.queryByRole('button', { name: /resume/i })).not.toBeInTheDocument()
  })

  it('says by its name what became of one whose job was taken back, until the next change', async () => {
    await mount('applied')
    await press(`Tailor my resume for ${OF_HARBOUR}`)
    await press(/^Write it now/)
    await press(`Undo the mark on ${OF_HARBOUR}`)

    await later(2_000)
    const line = screen.getByRole('status')
    expect(line).toHaveTextContent(
      `Undone. ${OF_HARBOUR}: its tailored resume is written, and is kept with the job.`,
    )

    await press(`Undo the mark on ${OF_TIDE}`)
    expect(line).not.toHaveTextContent('resume')
  })
})
