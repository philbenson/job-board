import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ListedLead } from '../../api/leads.ts'
import { briefAnswer, briefOfJobWith, writtenBriefWith } from '../../test/briefAnswers.ts'
import { asksBeforeLeaving } from '../../test/leaving.ts'
import { listedLeadWith } from '../../test/listedLeads.ts'
import { marksAnswer, markWith } from '../../test/markAnswers.ts'
import {
  resumeAnswer,
  resumeOfJobWith,
  stubResumeService,
  writtenResumeWith,
} from '../../test/resumeAnswers.ts'
import { LeadsPanel } from './LeadsPanel.tsx'

// Clerk replaced by a stand-in that hands out a session token, so no test
// reaches Clerk's servers.
const clerk = vi.hoisted(() => ({
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken: clerk.getToken }),
}))

const HARBOUR = listedLeadWith()
const TIDE = listedLeadWith({ posting_id: 8, title: 'Tide Clerk', has_resume: true })
const QUAY = listedLeadWith({ posting_id: 9, title: 'Quay Planner' })
const OF_HARBOUR = 'Harbour Engineer, Ottermere Example, Remote'
const OF_TIDE = 'Tide Clerk, Ottermere Example, Remote'
const OF_QUAY = 'Quay Planner, Ottermere Example, Remote'

const later = (milliseconds: number) => act(() => vi.advanceTimersByTimeAsync(milliseconds))
const written = () =>
  resumeAnswer(200, resumeOfJobWith({ resume: writtenResumeWith(), left: 9 }))
const failed = () => resumeAnswer(200, resumeOfJobWith({ failure: 'declined', last_asked: 21, left: 9 }))

/** The panel over `leads`, whose resume routes answer as told; marking takes a lead off. */
async function mount(leads: ListedLead[], end = written) {
  let kept = leads
  let answersMarks = true
  let changes = 0
  const briefs = [
    briefOfJobWith(),
    briefOfJobWith({ brief: writtenBriefWith(), left: 9 }),
  ]
  const service = stubResumeService({
    read: [() => resumeAnswer(200, resumeOfJobWith()), end],
    write: [() => resumeAnswer(202, resumeOfJobWith({ running: true, last_asked: 21, left: 9 }))],
    others: (url, init) => {
      if (url.endsWith('/brief')) {
        return init?.method === 'POST'
          ? briefAnswer(202, briefOfJobWith({ running: true, last_asked: 12, left: 9 }))
          : briefAnswer(200, (briefs.length > 1 ? briefs.shift() : briefs[0])!)
      }
      if (init?.method === 'PUT') {
        if (!answersMarks) {
          return new Promise(() => {})
        }
        const posting_id = Number(url.replace('/api/marks/', ''))
        kept = kept.filter((lead) => lead.posting_id !== posting_id)
        return marksAnswer(200, markWith({ posting_id }))
      }
      return Promise.resolve(Response.json({ leads: kept, total: kept.length }))
    },
  })
  const onWritingEnded = vi.fn<() => void>()
  const { rerender } = render(<LeadsPanel changes={0} onWritingEnded={onWritingEnded} />)
  await later(0)
  return {
    ...service,
    onWritingEnded,
    comeBack: () => {
      kept = leads
    },
    /** Has each mark from now on wait for its answer. */
    holdMarks: () => {
      answersMarks = false
    },
    /** Its posting closes, so the next list does not hold it. */
    close: (closed: ListedLead) => {
      kept = kept.filter((lead) => lead !== closed)
    },
    readAgain: async () => {
      changes += 1
      rerender(<LeadsPanel changes={changes} onWritingEnded={onWritingEnded} />)
      await later(0)
    },
  }
}

const button = (name: string | RegExp) => screen.getByRole('button', { name })

async function press(name: string | RegExp) {
  fireEvent.click(button(name))
  await later(0)
}

/** The panel's own lines, which come before those of anything written. */
const statusLine = () => screen.getAllByRole('status')[0]
const alertLine = () => screen.getAllByRole('alert')[0]

describe('the tailored resumes in the list of leads', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    clerk.getToken.mockResolvedValue('header.payload.signature')
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('offers one below each lead beside the brief, or shows the one there is, and asks for nothing', async () => {
    const { asked } = await mount([HARBOUR, TIDE])

    expect(button(`Write a brief about ${OF_HARBOUR}`)).toBeVisible()
    expect(button(`Tailor my resume for ${OF_HARBOUR}`)).toBeVisible()
    expect(button(`Show the tailored resume for ${OF_TIDE}`)).toBeVisible()
    expect(asked).toEqual([])
  })

  it('has one of each written about one job at the same time, each in its own lines', async () => {
    const { onWritingEnded } = await mount([HARBOUR])
    await press(`Write a brief about ${OF_HARBOUR}`)
    await press(/^Write it now, the brief/)
    await press(`Tailor my resume for ${OF_HARBOUR}`)
    await press(/^Write it now, the tailored resume/)
    const lead = within(screen.getAllByRole('listitem')[0]!)
    expect(lead.getAllByRole('status').map((line) => line.textContent)).toEqual([
      'Writing your brief…',
      'Writing your tailored resume…',
    ])

    await later(2_000)

    expect(lead.getByText('Your brief is written, below.')).toBeVisible()
    expect(lead.getByText('Your tailored resume is written, below.')).toBeVisible()
    expect(onWritingEnded).toHaveBeenCalledTimes(2)
  })

  describe('when a job leaves the list with words typed over its resume', () => {
    const KEPT = `What you typed over the tailored resume for ${OF_TIDE} is not saved. Its job is not among the leads and applications this page shows now, so it is kept here.`
    const said = (job: string) => `What you typed for ${job} is kept, above the leads.`

    async function typeOver(job: string) {
      await press(`Tailor my resume for ${job}`)
      await press(/^Change the text/)
      fireEvent.change(screen.getByRole('textbox', { name: /tailored/ }), {
        target: { value: 'Typed by hand' },
      })
    }

    async function leave(leads = [TIDE]) {
      const panel = await mount(leads)
      const { readAgain } = panel
      await press(`Show the tailored resume for ${OF_TIDE}`)
      await press(/^Close the tailored resume/)
      await typeOver(OF_TIDE)
      expect(screen.queryByText(KEPT)).not.toBeInTheDocument()
      await press(`I applied to ${OF_TIDE}`)
      await readAgain()
      expect(
        screen.queryByRole('button', { name: `I applied to ${OF_TIDE}` }),
      ).not.toBeInTheDocument()
      return panel
    }

    it('keeps them on the page, to read, to copy or to let go', async () => {
      const writeText = vi.fn<(text: string) => Promise<void>>().mockResolvedValue()
      vi.stubGlobal('navigator', { clipboard: { writeText } })
      await leave()

      expect(screen.getByText(KEPT)).toBeVisible()
      expect(asksBeforeLeaving()).toBe(true)
      fireEvent.click(screen.getByText('What you typed'))
      expect(screen.getByText('Typed by hand')).toBeVisible()
      await press(/^Copy as text/)
      expect(writeText).toHaveBeenCalledWith('Typed by hand')
      expect(screen.getByText('Copied.')).toBeVisible()

      button(/^Let it go/).focus()
      await press(/^Let it go/)
      expect(button(/^Keep it/)).toHaveFocus()
      await press(/^Keep it/)
      expect(button(/^Let it go/)).toHaveFocus()
      await press(/^Let it go/)
      await press(/^Lose what I typed/)
      expect(screen.queryByText(KEPT)).not.toBeInTheDocument()
      expect(screen.getByRole('heading', { name: 'Your leads' })).toHaveFocus()
      expect(asksBeforeLeaving()).toBe(false)
    })

    it('says in its status line, by the name of the job, that they are kept, until something else is done', async () => {
      const { readAgain } = await leave([TIDE, HARBOUR])
      const SAID = said(OF_TIDE)

      expect(statusLine().textContent).toBe(`Saved. ${SAID}`)
      await readAgain()
      expect(statusLine()).toHaveTextContent(SAID)
      await press(`I applied to ${OF_HARBOUR}`)
      expect(statusLine()).toHaveTextContent('Saved')
      expect(statusLine()).not.toHaveTextContent(SAID)
      expect(screen.getByText(KEPT)).toBeVisible()
    })

    it('says no more that they are kept once a search is made', async () => {
      await leave([TIDE, HARBOUR])

      await press('Find leads')

      expect(statusLine().textContent).toBe('1 lead found')
      expect(screen.getByText(KEPT)).toBeVisible()
    })

    it('says it of each job that left since anything was done', async () => {
      const { close, readAgain } = await leave([TIDE, HARBOUR])
      await typeOver(OF_HARBOUR)
      close(HARBOUR)
      await readAgain()

      expect(statusLine().textContent).toBe(`Saved. ${said(OF_TIDE)} ${said(OF_HARBOUR)}`)
    })

    it('says it of a job that left after another change, and not again of the one before', async () => {
      const { readAgain } = await leave([TIDE, HARBOUR])
      await typeOver(OF_HARBOUR)
      await press(`I applied to ${OF_HARBOUR}`)
      await readAgain()

      expect(statusLine().textContent).toBe(`Saved. ${said(OF_HARBOUR)}`)
      expect(screen.getByText(KEPT)).toBeVisible()
    })

    it('says it still when a button is pressed again while its change runs', async () => {
      const { close, holdMarks, readAgain } = await leave([TIDE, HARBOUR, QUAY])
      await typeOver(OF_HARBOUR)
      holdMarks()
      await press(`I applied to ${OF_QUAY}`)
      close(HARBOUR)
      await readAgain()

      await press(`I applied to ${OF_QUAY}`)

      expect(statusLine().textContent).toBe(`Saving… ${said(OF_HARBOUR)}`)
    })

    it('moves focus from them to the heading when a list shows the job again', async () => {
      const { readAgain, comeBack } = await leave()
      button(/^Copy as text/).focus()
      comeBack()
      await readAgain()

      expect(screen.queryByText(KEPT)).not.toBeInTheDocument()
      expect(screen.getAllByRole('listitem')[0]).toHaveTextContent('Tide Clerk')
      expect(screen.getByRole('heading', { name: 'Your leads' })).toHaveFocus()
    })

    it('says so when the browser will not copy them', async () => {
      vi.stubGlobal('navigator', { clipboard: { writeText: () => Promise.reject(new Error('no')) } })
      await leave()

      await press(/^Copy as text/)

      expect(
        screen.getByText('Could not copy it. Open “What you typed”, select the text and copy that.'),
      ).toBeVisible()
    })
  })

  it('keeps one being written below its lead once that is marked, and says by its name that it is done', async () => {
    const { onWritingEnded, readAgain } = await mount([HARBOUR])
    await press(`Tailor my resume for ${OF_HARBOUR}`)
    await press(/^Write it now/)
    await press(`I applied to ${OF_HARBOUR}`)
    const lead = within(screen.getAllByRole('listitem')[0]!)
    expect(lead.getByRole('status')).toHaveTextContent('Writing your tailored resume…')
    expect(screen.queryByRole('button', { name: /brief/ })).not.toBeInTheDocument()

    await readAgain()
    await later(2_000)

    expect(statusLine()).toHaveTextContent(
      `${OF_HARBOUR}: its tailored resume is written, and is kept with the job.`,
    )
    expect(onWritingEnded).toHaveBeenCalledOnce()
  })

  it('offers none for a job that was marked with none opened, since the applications do', async () => {
    await mount([HARBOUR])

    await press(`I applied to ${OF_HARBOUR}`)

    expect(screen.getAllByRole('listitem')[0]).toHaveTextContent('Harbour Engineer')
    expect(screen.queryByRole('button', { name: /resume/ })).not.toBeInTheDocument()
  })

  it('says by its name why one was not written whose lead has left, until the person does something else', async () => {
    const { readAgain } = await mount([HARBOUR, TIDE], failed)
    await press(`Tailor my resume for ${OF_HARBOUR}`)
    await press(/^Write it now/)
    await press(`I applied to ${OF_HARBOUR}`)
    await readAgain()
    await later(2_000)
    expect(alertLine()).toHaveTextContent(
      `${OF_HARBOUR}: Your tailored resume was not written. The model declined to reply.`,
    )

    await press(`I applied to ${OF_TIDE}`)

    expect(alertLine()).toBeEmptyDOMElement()
  })
})
