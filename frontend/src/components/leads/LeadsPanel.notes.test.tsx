import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { JobNote } from '../../api/jobNotes.ts'
import type { LeadQuery, ListedLead } from '../../api/leads.ts'
import { jobNoteWith } from '../../test/jobNotes.ts'
import { leadsBody, listedLeadWith } from '../../test/listedLeads.ts'
import { marksAnswer, markWith } from '../../test/markAnswers.ts'
import { stubFetch } from '../../test/requests.ts'
import { signedIn } from '../../test/signedIn.ts'
import { LeadsPanel } from './LeadsPanel.tsx'

vi.mock('@clerk/react', () => ({ useAuth: () => ({ getToken: signedIn }) }))

const PAGE = 2
const OWN_FIT = /Your fit 5 out of 5/
const NAMES = ['Harbour Engineer', 'Tide Clerk', 'Quay Planner', 'Pier Fitter', 'Lock Keeper']
const LEADS = NAMES.map((title, place) => listedLeadWith({ posting_id: place + 1, title }))
const ON_HARBOUR = 'on Harbour Engineer, Ottermere Example, Remote'

/**
 * The leads, two to a page, and the note beside each, kept as they are sent. The leads that
 * the person thinks fit them worst come last, and a marked one is no lead any more.
 */
function service(leads: ListedLead[], notes: Record<number, Partial<JobNote>> = {}) {
  let kept = leads
  let arrived = Promise.resolve()
  const offsets: number[] = []
  let losing = false
  const order = ({ own_fit }: ListedLead) => own_fit ?? 3
  stubFetch((url, init) => {
    const id = Number(url.match(/\d+/)?.[0])
    if (url.startsWith('/api/marks')) {
      kept = kept.filter((lead) => lead.posting_id !== id)
      return marksAnswer(200, markWith({ posting_id: id }))
    }
    if (url.endsWith('/note')) {
      if (init?.method === 'PUT') {
        const note = JSON.parse(String(init.body)) as JobNote
        const { own_fit, still_weighing } = note
        notes[id] = note
        kept = kept.map((lead) =>
          lead.posting_id === id ? { ...lead, own_fit, still_weighing, noted: true } : lead,
        )
      }
      return losing && init?.method === 'PUT'
        ? Promise.reject(new TypeError('Failed to fetch'))
        : Promise.resolve(Response.json(jobNoteWith(notes[id])))
    }
    const { offset, still_weighing } = JSON.parse(String(init?.body)) as LeadQuery & {
      offset: number
    }
    offsets.push(offset)
    const found = kept
      .filter((lead) => !still_weighing || lead.still_weighing !== null)
      .toSorted((one, other) => order(other) - order(one))
    const page = leadsBody(found.slice(offset, offset + PAGE), {
      total: found.length,
      weighing: kept.some((lead) => lead.still_weighing !== null),
    })
    return arrived.then(() => Response.json(page))
  })
  return {
    offsets,
    lose: () => {
      losing = true
    },
    /** Holds back the lists asked for from now on, until what it returns is called. */
    holdLists: () => {
      let letGo = () => {}
      arrived = new Promise((resolve) => {
        letGo = resolve
      })
      return () => {
        letGo()
      }
    },
  }
}

let user: ReturnType<typeof userEvent.setup>
const button = (name: string | RegExp) => screen.getByRole('button', { name })
const press = (name: string | RegExp) => user.click(button(name))
const titles = () =>
  screen
    .getAllByRole('heading', { level: 3 })
    .map((title) => title.textContent)
    .slice(1)
const row = (title = 'Harbour Engineer') =>
  within(screen.getByRole('heading', { level: 3, name: title }).closest('li') ?? document.body)
const panelLine = (role: 'status' | 'alert') => screen.getAllByRole(role)[0]

async function writeOnHarbour(fit?: string, why?: string): Promise<void> {
  await press(/^(Write a|Show your) note on Harbour/)
  const change = await waitFor(
    () => screen.queryByRole('form', { name: /^Your note/ }) ?? button(/^Change your note/),
  )
  if (change.tagName === 'BUTTON') {
    await user.click(change)
    await screen.findByRole('form', { name: /^Your note/ })
  }
  if (fit !== undefined) {
    await user.selectOptions(screen.getByLabelText('How well the job fits you'), fit)
  }
  if (why !== undefined) {
    await user.clear(screen.getByLabelText('Why you are still weighing it'))
    if (why !== '') {
      await user.type(screen.getByLabelText('Why you are still weighing it'), why)
    }
  }
}
const save = () => press(`Save: your note ${ON_HARBOUR}`)

async function mount(): Promise<void> {
  render(<LeadsPanel />)
  await screen.findByText(/^Showing/)
}

beforeEach(() => {
  user = userEvent.setup()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('writing a note in the list of leads', () => {
  it('says the new fit and reason on the row before the list is read again', async () => {
    const { holdLists, offsets } = service(LEADS)
    await mount()
    await writeOnHarbour('5 out of 5', 'The commute.')
    const letListsGo = holdLists()
    await save()

    expect(await row().findByText(OWN_FIT, { selector: 'span' })).toBeVisible()
    expect(row().getByText('Still weighing: The commute.', { selector: 'p' })).toBeVisible()
    expect(panelLine('status')).toHaveTextContent('Note saved')
    expect(offsets).toEqual([0, 0])

    letListsGo()
    expect(await screen.findByRole('checkbox', { name: /still weighing/ })).toBeVisible()
  })

  it('keeps the job on the page, with its note open and focus, when the save moves it down', async () => {
    const { offsets } = service(LEADS)
    await mount()
    await writeOnHarbour('1 out of 5')
    await save()

    await waitFor(() => {
      expect(titles()).toEqual(['Tide Clerk', 'Quay Planner', 'Pier Fitter', 'Lock Keeper', 'Harbour Engineer'])
    })
    expect(offsets).toEqual([0, 0, 2, 4])
    expect(button(`Close your note ${ON_HARBOUR}`)).toHaveFocus()
  })

  it('leaves the job among those still weighed until the next list, once its reason is gone', async () => {
    const still_weighing = 'The commute.'
    const [harbour, ...others] = LEADS
    const { offsets } = service([{ ...harbour!, still_weighing, noted: true }, ...others], {
      1: { still_weighing },
    })
    await mount()
    await user.click(screen.getByRole('checkbox', { name: /still weighing/ }))
    await press('Find leads')
    await screen.findByText('1 lead found')
    await writeOnHarbour(undefined, '')
    await save()

    await waitFor(() => {
      expect(row().queryByText(/^Still weighing/)).toBeNull()
    })
    expect(offsets).toEqual([0, 0])
    expect(button(`Close your note ${ON_HARBOUR}`)).toHaveFocus()

    await press('Find leads')
    await screen.findByText('0 leads found')
  })

  it('leaves a job just marked in its place when a note is written beside it', async () => {
    const { offsets } = service(LEADS)
    await mount()
    await press(/^I applied to Harbour/)
    await writeOnHarbour('5 out of 5')
    await save()

    expect(await row().findByText(OWN_FIT, { selector: 'span' })).toBeVisible()
    expect(offsets).toEqual([0])
  })

  it('does not search while words beside a job are not saved, and says why', async () => {
    const { offsets } = service(LEADS)
    await mount()
    await writeOnHarbour(undefined, 'The com')
    await press('Find leads')

    expect(panelLine('alert')).toHaveTextContent(
      'What you typed beside Harbour Engineer, Ottermere Example, Remote is not saved. Save it or cancel it first.',
    )
    expect(offsets).toEqual([0])
    expect(screen.getByLabelText('Why you are still weighing it')).toHaveValue('The com')

    await press(`Cancel: your note ${ON_HARBOUR}`)
    expect(panelLine('alert')).toBeEmptyDOMElement()
    await press('Find leads')
    expect(await screen.findByText('5 leads found')).toBeVisible()
  })

  it('does not mark the job that they are beside, and marks another', async () => {
    service(LEADS)
    await mount()
    await writeOnHarbour(undefined, 'The com')
    await press(/^I applied to Harbour/)

    expect(
      row().getByText('What you typed beside this job is not saved. Save it or cancel it first.'),
    ).toBeVisible()
    expect(screen.getByLabelText('Why you are still weighing it')).toHaveValue('The com')

    await press(/^I applied to Tide/)
    expect(await screen.findByRole('button', { name: /^Undo applying to Tide/ })).toBeVisible()
    expect(row().queryByText(/^What you typed/)).toBeNull()
  })

  it('has Show more read the whole list again after a save that may have been made', async () => {
    const { lose, offsets } = service(LEADS)
    await mount()
    await writeOnHarbour('5 out of 5')
    lose()
    await save()
    await screen.findByText(/^Could not tell whether your note was saved/)
    expect(offsets).toEqual([0])

    await press(/^Show more/)
    await waitFor(() => {
      expect(offsets).toEqual([0, 0, 2])
    })
  })
})
