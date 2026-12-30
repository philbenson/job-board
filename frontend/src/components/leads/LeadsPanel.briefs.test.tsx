import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ListedLead } from '../../api/leads.ts'
import {
  briefAnswer,
  briefOfJobWith,
  stubBriefService,
  writtenBriefWith,
} from '../../test/briefAnswers.ts'
import { listedLeadWith } from '../../test/listedLeads.ts'
import { marksAnswer, markWith, undoneAnswer } from '../../test/markAnswers.ts'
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
const TIDE = listedLeadWith({ posting_id: 8, title: 'Tide Clerk', has_brief: true })
const OF_HARBOUR = 'Harbour Engineer, Ottermere Example, Remote'
const OF_TIDE = 'Tide Clerk, Ottermere Example, Remote'

const later = (milliseconds: number) => act(() => vi.advanceTimersByTimeAsync(milliseconds))
const running = () => briefAnswer(202, briefOfJobWith({ running: true, last_asked: 12, left: 9 }))
const none = () => briefAnswer(200, briefOfJobWith())
const written = () =>
  briefAnswer(200, briefOfJobWith({ brief: writtenBriefWith(), left: 9 }))
const failed = () => briefAnswer(200, briefOfJobWith({ failure: 'declined', last_asked: 12, left: 9 }))

/** The panel over `leads`, whose brief routes answer as told; marking takes a lead off. */
async function mount(leads: ListedLead[], end = written) {
  let kept = leads
  let arrived = Promise.resolve()
  const service = stubBriefService({
    read: [none, end],
    write: [running],
    others: (url, init) => {
      if (init?.method === 'PUT') {
        const posting_id = Number(url.replace('/api/marks/', ''))
        kept = kept.filter((lead) => lead.posting_id !== posting_id)
        return marksAnswer(200, markWith({ posting_id }))
      }
      if (init?.method === 'DELETE') {
        return undoneAnswer()
      }
      return arrived.then(() => Response.json({ leads: kept, total: kept.length }))
    },
  })
  const onWritingEnded = vi.fn<() => void>()
  const { rerender } = render(<LeadsPanel changes={0} onWritingEnded={onWritingEnded} />)
  await later(0)
  return {
    ...service,
    onWritingEnded,
    readAgain: async () => {
      rerender(<LeadsPanel changes={1} onWritingEnded={onWritingEnded} />)
      await later(0)
    },
    /** Holds back the lists asked for from now on, until what it returns is called. */
    holdLists: () => {
      let letGo = () => {}
      arrived = new Promise((resolve) => {
        letGo = resolve
      })
      return async () => {
        letGo()
        await later(0)
      }
    },
  }
}

const button = (name: string | RegExp) => screen.getByRole('button', { name })

async function press(name: string | RegExp) {
  fireEvent.click(button(name))
  await later(0)
}

/** The panel's own lines, which come before those of any brief. */
const statusLine = () => screen.getAllByRole('status')[0]
const alertLine = () => screen.getAllByRole('alert')[0]

describe('the briefs in the list of leads', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    clerk.getToken.mockResolvedValue('header.payload.signature')
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('offers one below each lead, or shows the one there is, and asks once for the one opened', async () => {
    const { asked } = await mount([HARBOUR, TIDE])

    expect(button(`Write a brief about ${OF_HARBOUR}`)).toBeVisible()
    expect(asked).toEqual([])
    await press(`Show the brief about ${OF_TIDE}`)

    expect(asked).toEqual(['GET 8/brief'])
    expect(screen.getByRole('heading', { level: 4 })).toHaveTextContent('Brief about this job')
  })

  it('heads a brief one level under its lead when the leads are listed by company', async () => {
    await mount([HARBOUR, TIDE])
    fireEvent.click(screen.getByRole('checkbox', { name: /company/i }))
    fireEvent.click(button('Find leads'))
    await later(0)

    await press(`Write a brief about ${OF_HARBOUR}`)

    expect(screen.getByRole('heading', { level: 5 })).toHaveTextContent('Brief about this job')
  })

  it('keeps a brief being written below its lead once that is marked and when the list is read again, and says it is done', async () => {
    const { onWritingEnded, readAgain } = await mount([HARBOUR])
    await press(`Write a brief about ${OF_HARBOUR}`)
    await press(/^Write it now/)
    await press(`I applied to ${OF_HARBOUR}`)
    const lead = within(screen.getAllByRole('listitem')[0]!)
    expect(lead.getByRole('status')).toHaveTextContent('Writing your brief…')

    await readAgain()
    expect(screen.queryByText('Harbour Engineer')).not.toBeInTheDocument()
    await later(2_000)

    expect(statusLine()).toHaveTextContent(
      `${OF_HARBOUR}: its brief is written, and is kept with the job.`,
    )
    expect(onWritingEnded).toHaveBeenCalledOnce()
  })

  it('offers none on a lead just marked, which the list of jobs applied to does, until that is undone', async () => {
    await mount([HARBOUR])

    await press(`I applied to ${OF_HARBOUR}`)
    expect(screen.queryByRole('button', { name: /brief/i })).not.toBeInTheDocument()
    await press(`Undo applying to ${OF_HARBOUR}`)

    expect(button(`Write a brief about ${OF_HARBOUR}`)).toBeVisible()
  })

  it('says by its name why one was not written whose lead has left, until the person does something else', async () => {
    const { readAgain } = await mount([HARBOUR, TIDE], failed)
    await press(`Write a brief about ${OF_HARBOUR}`)
    await press(/^Write it now/)
    await press(`I applied to ${OF_HARBOUR}`)
    await readAgain()
    await later(2_000)
    expect(alertLine()).toHaveTextContent(
      `${OF_HARBOUR}: Your brief was not written. The model declined to reply.`,
    )

    await press(`I applied to ${OF_TIDE}`)

    expect(alertLine()).toBeEmptyDOMElement()
  })

  it('says that a brief is done only once the leads being read are there', async () => {
    const { holdLists, readAgain } = await mount([HARBOUR, TIDE])
    await press(`Write a brief about ${OF_HARBOUR}`)
    await press(/^Write it now/)
    await press(`I applied to ${OF_HARBOUR}`)
    await readAgain()
    const letListsGo = holdLists()

    await press('Find leads')
    await later(2_000)
    expect(statusLine()).toHaveTextContent(/^Loading your leads…$/)

    await letListsGo()
    expect(statusLine()).toHaveTextContent(
      `1 lead found. ${OF_HARBOUR}: its brief is written, and is kept with the job.`,
    )
  })

  it('forgets what it said of a brief once the person searches', async () => {
    const { readAgain } = await mount([HARBOUR, TIDE])
    await press(`Write a brief about ${OF_HARBOUR}`)
    await press(/^Write it now/)
    await press(`I applied to ${OF_HARBOUR}`)
    await readAgain()
    await later(2_000)
    expect(statusLine()).toHaveTextContent('its brief is written')

    await press('Find leads')

    expect(statusLine()).toHaveTextContent(/^1 lead found$/)
  })
})
