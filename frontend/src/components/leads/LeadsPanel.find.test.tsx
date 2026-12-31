import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { EVERY_LEAD, type LeadQuery, type ListedLead } from '../../api/leads.ts'
import type { Mark, MarkToMake } from '../../api/marks.ts'
import { leadsBody, listedLeadWith } from '../../test/listedLeads.ts'
import { marksAnswer, markWith, standingAnswer, undoneAnswer } from '../../test/markAnswers.ts'
import { dayOfMoment } from '../wording/dayText.ts'
import { LeadsPanel } from './LeadsPanel.tsx'

const clerk = vi.hoisted(() => ({
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken: clerk.getToken }),
}))

const PAGE = 2
const RULE = 'The text to look for cannot contain control characters'

type Asked = LeadQuery & { offset: number }

/**
 * The search route over `leads`, two to a page, which finds by the company
 * and by what is still weighed or has closed, turns the list about for any order but the best
 * first, and puts the starred leads first; the marks route, which takes the lead marked off them
 * and puts it back; the stars route; and how a lead stands after those. `fail`
 * answers the next request a 500, `refuse` the next search the rule its text
 * breaks, `order` puts the leads in the order of these numbers, `lose` has the
 * next star, mark or undo made but its answer lost, `loseStanding` answers the
 * next read of how a lead stands a 500, and `hold` keeps the next search waiting
 * until the function it gives is called, as `holdChange` does the answer to the
 * next star or mark.
 */
function service(leads: ListedLead[]) {
  let kept = leads
  let failing = false
  let refusing = false
  let losing = false
  let losingStanding = false
  const marks = new Map<number, Mark>()
  let holding: Promise<void> | null = null
  let holdingChange: Promise<void> | null = null
  const late = async (answer: Response): Promise<Response> => {
    const wait = holdingChange
    const lost = losing
    holdingChange = null
    losing = false
    await wait
    if (lost) {
      throw new TypeError('the answer was lost')
    }
    return answer
  }
  const asked: Asked[] = []
  vi.stubGlobal('fetch', async (url: string, init?: RequestInit) => {
    if (url.endsWith('/standing')) {
      const id = Number(url.split('/').at(-2))
      const lost = losingStanding
      losingStanding = false
      const starred = kept.some((lead) => lead.posting_id === id && lead.starred)
      return lost
        ? new Response('{"detail": "down"}', { status: 500 })
        : standingAnswer({ mark: marks.get(id) ?? null, starred })
    }
    const fails = failing
    failing = false
    if (url.startsWith('/api/stars/')) {
      if (fails) {
        return late(new Response('{"detail": "down"}', { status: 500 }))
      }
      const id = Number(url.split('/').at(-1))
      if (!kept.some(({ posting_id }) => posting_id === id)) {
        return marksAnswer(404, { detail: 'no such lead' })
      }
      const starred = init?.method === 'PUT'
      kept = kept.map((lead) => (lead.posting_id === id ? { ...lead, starred } : lead))
      return late(new Response(null, { status: 204 }))
    }
    if (url.startsWith('/api/marks/')) {
      if (fails) {
        return late(await marksAnswer(500, { detail: 'down' }))
      }
      const id = Number(/\d+/.exec(url)?.[0])
      const undone = marks.get(id)
      if (init?.method === 'DELETE' && undone !== undefined) {
        marks.delete(id)
        kept = [listedLeadWith({ ...undone.lead, posting_id: id }), ...kept]
        return late(await undoneAnswer())
      }
      const lead = kept.find(({ posting_id }) => posting_id === id)
      if (lead === undefined) {
        return marksAnswer(404, { detail: 'no such lead' })
      }
      kept = kept.filter((other) => other !== lead)
      const { kind } = JSON.parse(String(init?.body)) as MarkToMake
      const mark = markWith({ posting_id: id, kind, lead })
      marks.set(id, mark)
      return late(await marksAnswer(200, mark))
    }
    const body = JSON.parse(String(init?.body)) as Asked
    asked.push(body)
    const found = kept.filter(
      ({ company, still_weighing, closed_at }) =>
        company.includes(body.company ?? '') &&
        (!body.still_weighing || still_weighing !== null) &&
        body.closed === (closed_at !== null),
    )
    const ordered = (body.sort === 'best' ? found : found.toReversed()).toSorted(
      (one, other) => Number(other.starred) - Number(one.starred),
    )
    const wait = holding
    holding = null
    await wait
    if (refusing) {
      refusing = false
      return Response.json(
        { detail: [{ type: 'text', loc: ['body', 'company'], msg: RULE }] },
        { status: 422 },
      )
    }
    return fails
      ? new Response('{"detail": "down"}', { status: 500 })
      : Response.json(
          leadsBody(ordered.slice(body.offset, body.offset + PAGE), {
            total: ordered.length,
            weighing: kept.some(({ still_weighing }) => still_weighing !== null),
          }),
        )
  })
  return {
    asked,
    add: (lead: ListedLead) => {
      kept = [lead, ...kept]
    },
    remove: (id: number) => {
      kept = kept.filter(({ posting_id }) => posting_id !== id)
    },
    order: (...ids: number[]) => {
      kept = kept.toSorted((one, other) => ids.indexOf(one.posting_id) - ids.indexOf(other.posting_id))
    },
    fail: () => {
      failing = true
    },
    refuse: () => {
      refusing = true
    },
    lose: () => {
      losing = true
    },
    loseStanding: () => {
      losingStanding = true
    },
    hold: () => {
      const { wait, go } = gate()
      holding = wait
      return go
    },
    holdChange: () => {
      const { wait, go } = gate()
      holdingChange = wait
      return go
    },
  }
}

function gate(): { wait: Promise<void>; go: () => void } {
  let open: () => void = () => {}
  const wait = new Promise<void>((resolve) => {
    open = resolve
  })
  return {
    wait,
    go: () => {
      open()
    },
  }
}

function job(posting_id: number, company = 'Ottermere Example'): ListedLead {
  return listedLeadWith({ posting_id, title: `Job ${posting_id}`, company })
}

const CLOSED = '2026-09-20T12:00:00Z'

function closedJob(posting_id: number): ListedLead {
  return { ...job(posting_id), closed_at: CLOSED }
}

/** Jobs 1 and 3 at Ottermere Example, 2 and 4 at Harbour Example. */
function fourJobs(): ListedLead[] {
  return [job(1), job(2, 'Harbour Example'), job(3), job(4, 'Harbour Example')]
}

function titles(): (string | null)[] {
  return screen.queryAllByRole('link', { name: /^Job / }).map((title) => title.textContent)
}

const form = () => screen.getByRole('search', { name: 'Find a lead' })
const company = () => within(form()).getByRole('textbox', { name: 'Company' })
const place = () => within(form()).getByRole('textbox', { name: 'Place' })
const jobsShown = () => within(form()).getByRole('combobox', { name: 'Jobs' })
const stillWeighing = () =>
  within(form()).getByRole('checkbox', { name: 'Only jobs you are still weighing' })
const find = () => within(form()).getByRole('button', { name: 'Find leads' })
const clear = () => within(form()).getByRole('button', { name: 'Clear what to find' })
const more = () => screen.getByRole('button', { name: 'Show more of your leads' })
const heading = () => screen.getByRole('heading', { level: 2, name: 'Your leads' })
const star = (title: string) => screen.getByRole('button', { name: `Star ${title}, Remote` })

// Lets settled requests reach the component before the page is read.
async function settle(): Promise<void> {
  await act(() => new Promise((resolve) => setTimeout(resolve, 0)))
}

async function shown(leads: ListedLead[]) {
  const user = userEvent.setup()
  const api = service(leads)
  const onMarked = vi.fn()
  render(<LeadsPanel onMarked={onMarked} />)
  await settle()
  return { user, api, onMarked }
}

async function comeBack(): Promise<void> {
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
  act(() => {
    document.dispatchEvent(new Event('visibilitychange'))
  })
  await settle()
}

beforeEach(() => {
  clerk.getToken.mockReset()
  clerk.getToken.mockResolvedValue('header.payload.signature')
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('finding a lead', () => {
  it('asks for all that was filled in once Find is pressed, and says how many were found', async () => {
    const { user, api } = await shown(fourJobs())
    expect(api.asked).toEqual([{ ...EVERY_LEAD, offset: 0 }])
    expect(screen.getByRole('status')).toBeEmptyDOMElement()

    await user.type(company(), ' Harbour ')
    await user.type(place(), 'Denver')
    await user.click(within(form()).getByRole('checkbox', { name: 'Remote' }))
    await user.click(within(form()).getByRole('checkbox', { name: 'On site' }))
    await user.selectOptions(within(form()).getByLabelText('Published'), 'The last week')
    await user.selectOptions(within(form()).getByLabelText('Order'), 'Newest first')
    await user.click(
      within(form()).getByRole('checkbox', { name: 'Keep each company’s leads together' }),
    )
    await settle()
    expect(api.asked).toHaveLength(1)

    await user.click(find())
    await settle()

    expect(api.asked.slice(1)).toEqual([
      {
        company: 'Harbour',
        place: 'Denver',
        workplaces: ['remote', 'on-site'],
        published_within_days: 7,
        still_weighing: false,
        closed: false,
        sort: 'newest',
        by_company: true,
        offset: 0,
      },
    ])
    expect(titles()).toEqual(['Job 4', 'Job 2'])
    expect(screen.getByRole('status')).toHaveTextContent(/^2 leads found$/)
    expect(find()).toHaveFocus()
  })

  it('looks for text pasted with tabs in it as if they were spaces', async () => {
    const { user, api } = await shown(fourJobs())

    await user.click(company())
    await user.paste('Harbour\tExample')
    await user.click(find())
    await settle()

    expect(api.asked[1]).toEqual({ ...EVERY_LEAD, company: 'Harbour Example', offset: 0 })
    expect(titles()).toEqual(['Job 2', 'Job 4'])
  })

  it('gives the reason in the service’s words when it does not look for what was typed', async () => {
    const { user, api } = await shown(fourJobs())
    api.refuse()

    await user.type(company(), 'Harbour{Enter}')
    await settle()

    expect(screen.getAllByRole('alert').map((line) => line.textContent)).toContain(`${RULE}.`)
    expect(titles()).toEqual(['Job 1', 'Job 2'])
  })

  it('asks for nothing by a box left blank, and finds on Enter', async () => {
    const { user, api } = await shown(fourJobs())

    await user.type(place(), '   {Enter}')
    await settle()

    expect(api.asked[1]).toEqual({ ...EVERY_LEAD, offset: 0 })
  })

  it('clears the form and shows every lead, best first, when asked', async () => {
    const { user, api } = await shown([...fourJobs(), job(5, 'Quayside Example')])
    await user.type(company(), 'Quayside')
    await user.selectOptions(within(form()).getByLabelText('Order'), 'Newest first')
    await user.click(find())
    await settle()
    expect(titles()).toEqual(['Job 5'])
    expect(screen.getByRole('status')).toHaveTextContent(/^1 lead found$/)

    await user.click(clear())
    await settle()

    expect(company()).toHaveValue('')
    expect(within(form()).getByLabelText('Order')).toHaveDisplayValue('Best first')
    expect(api.asked.at(-1)).toEqual({ ...EVERY_LEAD, offset: 0 })
    expect(titles()).toEqual(['Job 1', 'Job 2'])
    expect(screen.getByRole('status')).toHaveTextContent(/^5 leads found$/)
  })

  it('says none match and keeps the form when nothing is found', async () => {
    const { user } = await shown(fourJobs())

    await user.type(company(), 'Nowhere{Enter}')
    await settle()

    expect(titles()).toEqual([])
    expect(screen.getByRole('status')).toHaveTextContent(/^0 leads found$/)
    expect(
      screen.getByText(
        'No leads match: company “Nowhere”. Ask for less, or clear the form to see them all.',
      ),
    ).toBeInTheDocument()
    expect(screen.queryByText(/^No leads to show/)).not.toBeInTheDocument()
    expect(company()).toHaveValue('Nowhere')
  })

  it('says what the list shows, whatever the form holds since', async () => {
    const { user, api } = await shown(fourJobs())
    expect(screen.queryByText(/^Only leads that match/)).not.toBeInTheDocument()

    await user.type(company(), 'Harbour{Enter}')
    await settle()
    expect(screen.getByText('Only leads that match: company “Harbour”.')).toBeInTheDocument()

    api.fail()
    await user.click(clear())
    await settle()
    await comeBack()

    // The form is empty and the failure forgotten, and the list is as it was.
    expect(company()).toHaveValue('')
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    expect(titles()).toEqual(['Job 2', 'Job 4'])
    expect(screen.getByText('Only leads that match: company “Harbour”.')).toBeInTheDocument()

    await user.click(clear())
    await settle()
    expect(titles()).toEqual(['Job 1', 'Job 2'])
    expect(screen.queryByText(/^Only leads that match/)).not.toBeInTheDocument()
  })

  it('says there are no leads, not that none match, when only an order was asked for', async () => {
    const { user, api } = await shown([job(1)])
    api.remove(1)

    await user.selectOptions(within(form()).getByLabelText('Order'), 'Newest first')
    await user.click(find())
    await settle()

    expect(screen.getByText(/^No leads to show/)).toBeInTheDocument()
    expect(screen.queryByText(/^No leads match/)).not.toBeInTheDocument()
  })

  it('shows the order the leads are in when it comes back after they were all gone', async () => {
    const { user, api } = await shown([job(1)])
    api.remove(1)
    await user.selectOptions(within(form()).getByLabelText('Order'), 'Newest first')
    await user.click(find())
    await settle()
    expect(screen.queryByRole('search')).not.toBeInTheDocument()

    api.add(job(2))
    await comeBack()

    expect(titles()).toEqual(['Job 2'])
    expect(api.asked.at(-1)).toMatchObject({ sort: 'newest' })
    expect(within(form()).getByLabelText('Order')).toHaveDisplayValue('Newest first')
  })

  it('finds the jobs they are still weighing, on any page, and offers it to nobody who weighs none', async () => {
    const weighed = { ...job(4), still_weighing: 'The move.', noted: true }
    const { user, api } = await shown([job(1), job(2), job(3), weighed])
    expect(titles()).toEqual(['Job 1', 'Job 2'])

    await user.click(stillWeighing())
    await user.click(find())
    await settle()

    expect(api.asked.at(-1)).toEqual({ ...EVERY_LEAD, still_weighing: true, offset: 0 })
    expect(titles()).toEqual(['Job 4'])
    expect(screen.getByText('Only leads that match: still being weighed.')).toBeInTheDocument()

    // They weigh it no more, and may still take the condition off.
    api.remove(4)
    await comeBack()
    expect(screen.getByText(/^No leads match: still being weighed\./)).toBeInTheDocument()
    expect(stillWeighing()).toBeChecked()

    await user.click(clear())
    await settle()
    expect(titles()).toEqual(['Job 1', 'Job 2'])
    expect(within(form()).queryByText('Only jobs you are still weighing')).not.toBeInTheDocument()
  })

  it('shows the closed jobs in place of the open, each with the day, and all that can be done', async () => {
    const { user, api } = await shown([job(1), closedJob(2), closedJob(3), closedJob(4)])
    expect(titles()).toEqual(['Job 1'])
    expect(screen.queryByText(/No longer listed/)).not.toBeInTheDocument()
    expect(screen.getByText('It is not known how long the application form is.')).toBeVisible()

    await user.selectOptions(jobsShown(), 'Closed jobs')
    await user.click(find())
    await settle()

    expect(api.asked.at(-1)).toEqual({ ...EVERY_LEAD, closed: true, offset: 0 })
    expect(titles()).toEqual(['Job 2', 'Job 3'])
    const list = screen.getByRole('list', { name: 'Your closed jobs, best first' })
    expect(within(list).getAllByText(/^No longer listed on its board since /)[0]).toHaveTextContent(
      `No longer listed on its board since ${dayOfMoment(CLOSED)}`,
    )
    // Nobody applies on a form that is gone.
    expect(within(list).queryByText(/application form/)).not.toBeInTheDocument()
    await user.click(more())
    await settle()
    expect(titles()).toEqual(['Job 2', 'Job 3', 'Job 4'])

    await user.click(star('Job 3, Ottermere Example'))
    await settle()
    expect(screen.getByRole('status')).toHaveTextContent(/^Starred\. It moves up/)
    await user.click(screen.getByRole('button', { name: 'I applied to Job 2, Ottermere Example, Remote' }))
    await settle()
    expect(screen.getByRole('status')).toHaveTextContent(/^Saved$/)
  })

  it('says that the person closed a job that they added', async () => {
    const own = { ...closedJob(2), source: 'own' }
    const { user } = await shown([job(1), own])

    await user.selectOptions(jobsShown(), 'Closed jobs')
    await user.click(find())
    await settle()

    expect(screen.getByText(`You closed this job on ${dayOfMoment(CLOSED)}`)).toBeVisible()
    expect(screen.queryByText(/on its board/)).not.toBeInTheDocument()
  })

  it('leads somebody with no open lead to the closed ones, and back', async () => {
    const { user, api } = await shown([closedJob(1)])
    expect(screen.getByText(/^No leads to show/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Show closed jobs' }))
    await settle()

    expect(titles()).toEqual(['Job 1'])
    expect(jobsShown()).toHaveDisplayValue('Closed jobs')
    expect(heading()).toHaveFocus()

    api.remove(1)
    await comeBack()
    expect(screen.getByText(/^No closed jobs\. /)).toBeInTheDocument()
    await user.click(clear())
    await settle()
    expect(screen.getByText(/^No leads to show/)).toBeInTheDocument()
  })

  it('tells the Place box how a place is read', async () => {
    await shown(fourJobs())

    expect(place()).toHaveAccessibleDescription(/type NY or WA for the states\.$/)
  })

  it('says that a lead with no date or no pay comes last unless it is starred', async () => {
    await shown(fourJobs())

    expect(form()).toHaveTextContent(
      'One that gives no date or no pay comes last when the order goes by it, unless you starred it.',
    )
  })

  it('has no form while there are no leads to find, and focus goes to the heading when it leaves', async () => {
    const { user, api } = await shown([job(1)])
    api.remove(1)

    await user.click(clear())
    await settle()

    expect(screen.queryByRole('search')).not.toBeInTheDocument()
    expect(screen.getByText(/^No leads to show/)).toBeInTheDocument()
    expect(heading()).toHaveFocus()
  })

  it.each([
    ['Best first', 'Your leads, best first', /^Starred leads come first\. The order follows your weights/],
    ['Newest first', 'Your leads, newest first', /^Starred leads come first\. The order goes by the date/],
    ['Highest posted pay first', 'Your leads, highest posted pay first', /^Starred leads come first\. The order goes by the most/],
  ])('names the list by its order, and says what it goes by: %s', async (order, name, note) => {
    const { user } = await shown(fourJobs())

    await user.selectOptions(within(form()).getByLabelText('Order'), order)
    await user.click(find())
    await settle()

    expect(screen.getByRole('list', { name })).toBeInTheDocument()
    expect(screen.getByText(note)).toBeInTheDocument()
    expect(screen.getAllByText(/The order /)).toHaveLength(1)
  })

  it("keeps each company's leads under its name, over every page, when asked", async () => {
    const { user } = await shown([
      job(1),
      job(3),
      job(5),
      job(2, 'Harbour Example'),
    ])
    const together = { name: 'Keep each company’s leads together' }
    expect(screen.queryByRole('heading', { name: 'Ottermere Example' })).not.toBeInTheDocument()

    await user.click(within(form()).getByRole('checkbox', together))
    expect(screen.queryByRole('heading', { name: 'Ottermere Example' })).not.toBeInTheDocument()
    await user.click(find())
    await settle()
    await user.click(more())
    await settle()

    const all = screen.getByRole('list', { name: 'Your leads by company, best first' })
    const companies = within(all).getAllByRole('heading', { level: 3 })
    expect(companies.map((one) => one.textContent)).toEqual([
      'Ottermere Example',
      'Harbour Example',
    ])
    const ottermere = within(all).getByRole('list', { name: 'Ottermere Example, best first' })
    const jobs = within(ottermere).getAllByRole('heading', { level: 4 })
    expect(jobs.map((one) => one.textContent)).toEqual(['Job 1', 'Job 3', 'Job 5'])
    expect(screen.getByText(/Each company stands where its first lead does\.$/)).toBeInTheDocument()
  })

  it('keeps one heading for a company whose lead moved to a later page', async () => {
    // The stand-in keeps the order it was given, as if Job 3 had been on the
    // first page until its place changed between the two reads.
    const { user } = await shown([job(1), job(2, 'Harbour Example'), job(3)])
    await user.click(
      within(form()).getByRole('checkbox', { name: 'Keep each company’s leads together' }),
    )
    await user.click(find())
    await settle()
    await user.click(more())
    await settle()

    expect(titles()).toEqual(['Job 1', 'Job 3', 'Job 2'])
    expect(screen.getAllByRole('heading', { name: 'Ottermere Example' })).toHaveLength(1)
  })

  it('shows more of what was found, and puts focus on the count once all is shown', async () => {
    const { user, api } = await shown([...fourJobs(), job(5)])
    await user.type(company(), 'Ottermere{Enter}')
    await settle()
    expect(screen.getByText('Showing 2 of 3.')).toBeInTheDocument()

    await user.click(more())
    await settle()

    expect(api.asked.at(-1)).toEqual({ ...EVERY_LEAD, company: 'Ottermere', offset: 2 })
    expect(titles()).toEqual(['Job 1', 'Job 3', 'Job 5'])
    expect(screen.queryByRole('button', { name: /Show more/ })).not.toBeInTheDocument()
    expect(screen.getByText('Showing 3 of 3.')).toHaveFocus()
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
  })

  it('says how many it shows once all are, to a person who has gone on to another control', async () => {
    const { user, api } = await shown(fourJobs())
    const go = api.hold()
    await user.click(more())
    await user.click(company())
    go()
    await settle()

    expect(titles()).toHaveLength(4)
    expect(company()).toHaveFocus()
    expect(screen.getByRole('status')).toHaveTextContent(/^Showing 4 of 4$/)
  })

  it('says how many are shown once more have loaded, until the list loads again or anything else is asked for', async () => {
    const { user, api } = await shown([...fourJobs(), job(5), job(6), job(7)])
    const status = screen.getByRole('status')

    await user.click(more())
    await settle()
    expect(status).toHaveTextContent(/^Showing 4 of 7$/)
    expect(more()).toHaveFocus()

    await comeBack()
    expect(status).toBeEmptyDOMElement()

    await user.click(more())
    await settle()
    expect(status).toHaveTextContent(/^Showing 6 of 7$/)
    api.fail()
    await user.click(star('Job 1, Ottermere Example'))
    await settle()
    expect(status).toBeEmptyDOMElement()
  })

  it('says on the alert line that stands, and beside the button, that more could not be loaded', async () => {
    const { user, api } = await shown(fourJobs())
    const standing = screen.getByRole('alert')
    api.fail()

    await user.click(more())
    await settle()

    expect(standing).toHaveTextContent(/^Could not load more. Try again.$/)
    expect(screen.getAllByRole('alert')).toEqual([standing])
    expect(more().previousElementSibling).toHaveTextContent('Could not load more. Try again.')
  })

  it('looks for the same again when the page comes back into view, and no longer says what was found', async () => {
    const { user, api } = await shown(fourJobs())
    await user.type(company(), 'Ottermere{Enter}')
    await settle()
    api.add(job(5))

    await comeBack()

    expect(titles()).toEqual(['Job 5', 'Job 1'])
    expect(screen.getByText('Showing 2 of 3.')).toBeInTheDocument()
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
  })

  it('keeps the list when a search fails, as the one read again and read on, and lets Find try again', async () => {
    const { user, api } = await shown(fourJobs())
    api.fail()

    await user.type(company(), 'Harbour{Enter}')
    await settle()

    expect(screen.getByRole('alert')).toHaveTextContent('Could not search your leads. Try again.')
    expect(screen.queryByRole('button', { name: /Retry/ })).not.toBeInTheDocument()
    expect(titles()).toEqual(['Job 1', 'Job 2'])
    expect(company()).toHaveValue('Harbour')

    await comeBack()
    expect(titles()).toEqual(['Job 1', 'Job 2'])
    await user.click(more())
    await settle()
    expect(titles()).toEqual(['Job 1', 'Job 2', 'Job 3', 'Job 4'])

    await user.click(find())
    await settle()
    expect(titles()).toEqual(['Job 2', 'Job 4'])
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
  })

  it('says once how many were found, and not again when what follows fails', async () => {
    const { user, api } = await shown([...fourJobs(), job(5)])
    const findOttermere = async () => {
      await user.clear(company())
      await user.type(company(), 'Ottermere{Enter}')
      await settle()
      expect(screen.getByRole('status')).toHaveTextContent(/^3 leads found$/)
    }

    await findOttermere()
    api.fail()
    await user.click(find())
    await settle()
    expect(screen.getByRole('alert')).toHaveTextContent('Could not search your leads.')
    expect(screen.getByRole('status')).toBeEmptyDOMElement()

    await findOttermere()
    api.fail()
    await user.click(more())
    await settle()
    expect(screen.getByRole('alert')).toHaveTextContent('Could not load more. Try again.')
    expect(screen.getByRole('status')).toBeEmptyDOMElement()

    await findOttermere()
    api.fail()
    await user.click(screen.getByRole('button', { name: /^I applied to Job 1,/ }))
    await settle()
    expect(screen.getByText('That is not saved yet. Try again.')).toBeInTheDocument()
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
  })

  it('says a search failed, not a refresh, when the page came back while it ran', async () => {
    const { user, api } = await shown(fourJobs())
    api.hold()
    await user.type(company(), 'Harbour{Enter}')
    api.fail()

    await comeBack()

    expect(screen.getByRole('alert')).toHaveTextContent('Could not search your leads. Try again.')
    expect(titles()).toEqual(['Job 1', 'Job 2'])
  })

  it('gives up a search for the next, and shows only what the last one found', async () => {
    const { user, api } = await shown(fourJobs())
    const go = api.hold()
    await user.type(company(), 'Harbour{Enter}')
    expect(screen.getByRole('status')).toHaveTextContent('Loading your leads…')

    await user.clear(company())
    await user.type(company(), 'Ottermere{Enter}')
    await settle()
    go()
    await settle()

    expect(titles()).toEqual(['Job 1', 'Job 3'])
  })

  it('shows the first page of a search, however many were shown before', async () => {
    const { user, api } = await shown(fourJobs())
    await user.click(more())
    await settle()
    expect(titles()).toHaveLength(4)

    await user.click(find())
    await settle()

    expect(api.asked.map(({ offset }) => offset)).toEqual([0, 2, 0])
    expect(titles()).toEqual(['Job 1', 'Job 2'])
  })
})

describe('a list whose order or length changes between two of its pages', () => {
  const eightJobs = () => Array.from({ length: 8 }, (_, n) => job(n + 1))
  const offsets = (api: { asked: Asked[] }) => api.asked.map(({ offset }) => offset)

  it('shows every lead after one press when two changed places over the edge of the last page', async () => {
    const { user, api } = await shown(fourJobs())
    api.order(1, 3, 2, 4)

    await user.click(more())
    await settle()

    expect(titles()).toEqual(['Job 1', 'Job 3', 'Job 2', 'Job 4'])
    expect(screen.queryByRole('button', { name: /Show more/ })).not.toBeInTheDocument()
  })

  it('reads on to the end when two changed places over an edge before that', async () => {
    const { user, api } = await shown(eightJobs())
    api.order(1, 3, 2, 4, 5, 6, 7, 8)

    await user.click(more())
    await settle()
    expect(titles()).toEqual(['Job 1', 'Job 3', 'Job 2', 'Job 4'])
    await user.click(more())
    await settle()
    await user.click(more())
    await settle()

    expect(titles()).toHaveLength(8)
    expect(screen.queryByRole('button', { name: /Show more/ })).not.toBeInTheDocument()
    // Only the page that repeated a lead had the list read from its start.
    expect(offsets(api)).toEqual([0, 2, 0, 2, 4, 6])
  })

  it('misses none when a lead leaves between two pages of a list read again', async () => {
    const { user, api } = await shown(eightJobs())
    await user.click(more())
    await settle()
    const go = api.hold()
    await comeBack()
    api.remove(1)

    go()
    await settle()

    expect(titles()).toEqual(['Job 2', 'Job 3', 'Job 4', 'Job 5'])
  })

  it('starts again once and no more, and has Show more read the whole list, when it changes under both readings', async () => {
    const { user, api } = await shown(eightJobs())
    await user.click(more())
    await settle()
    const goFirst = api.hold()
    await comeBack()
    api.remove(1)
    const goSecond = api.hold()
    goFirst()
    await settle()
    const goAgain = api.hold()
    goSecond()
    await settle()
    api.remove(2)

    goAgain()
    await settle()

    expect(titles()).toEqual(['Job 2', 'Job 3', 'Job 5', 'Job 6'])
    expect(offsets(api)).toEqual([0, 2, 0, 2, 0, 2])

    await user.click(more())
    await settle()
    expect(titles()).toEqual(['Job 3', 'Job 4', 'Job 5', 'Job 6', 'Job 7', 'Job 8'])
  })
})

describe('a reason for passing not sent yet', () => {
  const why = () => screen.getByRole('textbox', { name: 'Why pass? (optional)' })

  async function typed() {
    const page = await shown([job(1), job(2)])
    await page.user.click(screen.getByRole('button', { name: 'Pass on Job 2, Ottermere Example, Remote' }))
    await page.user.type(why(), 'Too far')
    page.api.add(job(3))
    return page
  }

  it('stays in its form when a better lead moves its own past those shown', async () => {
    await typed()

    await comeBack()

    expect(why()).toHaveValue('Too far')
    expect(titles()).toEqual(['Job 3', 'Job 1', 'Job 2'])
  })

  it('has nothing more read once the person looks for something else', async () => {
    const { user, api } = await typed()

    await user.type(company(), 'Example')
    await user.click(find())
    await settle()

    expect(titles()).toEqual(['Job 3', 'Job 1'])
    expect(api.asked).toHaveLength(2)
  })
})

describe('marking a lead while more are to be read', () => {
  const applied = (title: string) =>
    screen.getByRole('button', { name: `I applied to ${title}, Remote` })

  it('reads the list from its start on Show more, so none is missed and the marked one goes', async () => {
    const { user, api } = await shown([...fourJobs(), job(5)])
    await user.click(applied('Job 1, Ottermere Example'))
    await settle()
    expect(titles()).toEqual(['Job 1', 'Job 2'])

    await user.click(more())
    await settle()

    expect(api.asked.map(({ offset }) => offset)).toEqual([0, 0, 2])
    expect(titles()).toEqual(['Job 2', 'Job 3', 'Job 4', 'Job 5'])
    expect(screen.getByText('Showing 4 of 4.')).toBeInTheDocument()
  })

  it('reads the next page again when a lead is marked while it loads', async () => {
    const { user, api } = await shown([...fourJobs(), job(5)])
    const go = api.hold()
    await user.click(more())
    await user.click(applied('Job 2, Harbour Example'))
    await settle()
    go()
    await settle()

    expect(titles()).toEqual(['Job 1', 'Job 3', 'Job 4', 'Job 5'])
  })

  it('says what a search found, and no longer that a mark was saved', async () => {
    const { user } = await shown(fourJobs())
    await user.click(applied('Job 1, Ottermere Example'))
    await settle()
    expect(screen.getByRole('status')).toHaveTextContent('Saved')

    await user.click(find())
    await settle()

    expect(screen.getByRole('status')).toHaveTextContent(/^3 leads found$/)
  })
})

describe('starring a lead while more are to be read', () => {
  it('reads the list from its start on Show more, so the lead a star was taken from is not missed', async () => {
    const { user, api } = await shown([{ ...job(5), starred: true }, ...fourJobs()].toReversed())
    expect(titles()).toEqual(['Job 5', 'Job 4'])

    await user.click(star('Job 5, Ottermere Example'))
    await settle()
    expect(titles()).toEqual(['Job 5', 'Job 4'])
    await user.click(more())
    await settle()

    expect(api.asked.map(({ offset }) => offset)).toEqual([0, 0, 2])
    expect(titles()).toEqual(['Job 4', 'Job 3', 'Job 2', 'Job 1'])
    expect(screen.getByText('Showing 4 of 5.')).toBeInTheDocument()
  })

  it('misses none either when the star was taken away but the answer was lost', async () => {
    const { user, api } = await shown([{ ...job(5), starred: true }, ...fourJobs()].toReversed())
    api.lose()

    await user.click(star('Job 5, Ottermere Example'))
    await settle()
    expect(screen.getByRole('status')).toHaveTextContent('Star removed')
    await user.click(more())
    await settle()

    expect(titles()).toEqual(['Job 4', 'Job 3', 'Job 2', 'Job 1'])
  })

  it('puts a lead starred first when the list next loads', async () => {
    const { user } = await shown(fourJobs())
    await user.click(star('Job 2, Harbour Example'))
    await settle()
    expect(titles()).toEqual(['Job 1', 'Job 2'])

    await comeBack()

    expect(titles()).toEqual(['Job 2', 'Job 1'])
  })
})

describe('a list that loads after a lead was starred', () => {
  it('keeps the reason being typed for another lead of the company, and the focus on the star', async () => {
    const { user } = await shown([job(1), job(2)])
    await user.click(
      within(form()).getByRole('checkbox', { name: 'Keep each company’s leads together' }),
    )
    await user.click(find())
    await settle()
    const why = { name: 'Why pass? (optional)' }
    await user.click(
      screen.getByRole('button', { name: 'Pass on Job 1, Ottermere Example, Remote' }),
    )
    await user.type(screen.getByRole('textbox', why), 'Too far.')
    await user.click(star('Job 2, Ottermere Example'))
    await settle()

    await comeBack()

    expect(titles()).toEqual(['Job 2', 'Job 1'])
    expect(screen.getByRole('textbox', why)).toHaveValue('Too far.')
    expect(star('Job 2, Ottermere Example')).toHaveFocus()
  })

  it('says that the lead will move up while one above it has no star, and may while each above it has one', async () => {
    const { user } = await shown(fourJobs())
    const status = screen.getByRole('status')

    await user.click(star('Job 1, Ottermere Example'))
    await settle()
    expect(status).toHaveTextContent(/^Starred$/)

    await user.click(star('Job 2, Harbour Example'))
    await settle()
    expect(status).toHaveTextContent(/^Starred\. It may move up when the list next loads\.$/)

    await user.click(star('Job 1, Ottermere Example'))
    await user.click(star('Job 2, Harbour Example'))
    await user.click(star('Job 2, Harbour Example'))
    await settle()
    expect(status).toHaveTextContent(/^Starred\. It moves up when the list next loads\.$/)
  })

  it.each([
    ['will', 'It moves up', job(1), ['Job 2', 'Job 1']],
    ['may', 'It may move up', { ...job(1), starred: true }, ['Job 1', 'Job 2']],
  ])('no longer says that the lead %s move up', async (_, said, above, order) => {
    const { user } = await shown([above, job(2)])
    await user.click(star('Job 2, Ottermere Example'))
    await settle()
    expect(screen.getByRole('status')).toHaveTextContent(said)

    await comeBack()

    expect(titles()).toEqual(order)
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
  })

  it('says how many a search found when the lead was starred while it ran', async () => {
    const { user, api } = await shown(fourJobs())
    const go = api.hold()
    await user.type(company(), 'Harbour')
    await user.click(find())
    await user.click(star('Job 1, Ottermere Example'))
    await settle()
    go()
    await settle()

    expect(titles()).toEqual(['Job 2', 'Job 4'])
    expect(screen.getByRole('status')).toHaveTextContent(/^2 leads found$/)
  })

  it.each([
    ['Star removed', () => star('Job 1, Ottermere Example')],
    [
      'Saved',
      () => screen.getByRole('button', { name: 'I applied to Job 1, Ottermere Example, Remote' }),
    ],
  ])('still says what stays true: %s', async (said, button) => {
    const { user } = await shown([{ ...job(1), starred: true }, job(2)])
    await user.click(button())
    await settle()

    await comeBack()

    expect(screen.getByRole('status')).toHaveTextContent(said)
  })
})

describe('a change of which nothing is known, its answer lost and how the lead stands not read', () => {
  const UNSURE = 'We could not tell whether that was saved. Try again: it is safe to press twice.'
  const applied = () =>
    screen.getByRole('button', { name: 'I applied to Job 5, Ottermere Example, Remote' })

  it.each([
    ['a mark', applied, ['Job 4', 'Job 3', 'Job 2', 'Job 1']],
    // It stays among the leads, further down than the pages that are read.
    ['a star', () => star('Job 5, Ottermere Example'), ['Job 4', 'Job 3', 'Job 2', 'Job 1']],
  ])('says so after %s, and reads the whole list again on Show more, so none is missed', async (_, button, all) => {
    const { user, api } = await shown([{ ...job(5), starred: true }, ...fourJobs()].toReversed())
    api.lose()
    api.loseStanding()

    await user.click(button())
    await settle()
    expect(screen.getByText(UNSURE)).toBeInTheDocument()
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
    expect(titles()).toEqual(['Job 5', 'Job 4'])

    await user.click(more())
    await settle()
    expect(api.asked.map(({ offset }) => offset)).toEqual([0, 0, 2])
    expect(titles()).toEqual(all)
  })
})

describe('a list that loads after a change of which it was not known whether it was made', () => {
  const JOB_1 = 'Job 1, Ottermere Example, Remote'
  const UNSURE = /We could not tell whether that was (saved|undone)/
  const job1 = (what: string) => screen.getByRole('button', { name: `${what} ${JOB_1}` })
  const said = () => screen.queryByText(UNSURE)

  it.each([
    ['a star given', false, 'true'],
    ['a star taken away', true, 'false'],
  ])('no longer says to press again once it shows %s, which would undo it', async (_, before, pressed) => {
    const { user, api } = await shown([{ ...job(1), starred: before }])
    api.lose()
    api.loseStanding()
    await user.click(job1('Star'))
    await settle()
    expect(said()).toHaveTextContent('Try again: it is safe to press twice.')

    await comeBack()

    expect(job1('Star')).toHaveAttribute('aria-pressed', pressed)
    expect(said()).not.toBeInTheDocument()

    // Nor is it said again when the lead has left the list for another reason.
    api.remove(1)
    await comeBack()
    expect(said()).not.toBeInTheDocument()
  })

  it('says nothing of a star that a list shows by the time its answer is lost', async () => {
    const { user, api } = await shown(fourJobs())
    api.lose()
    api.loseStanding()
    const answerChange = api.holdChange()
    await user.click(job1('Star'))
    await comeBack()
    expect(job1('Star')).toHaveAttribute('aria-pressed', 'true')

    answerChange()
    await settle()

    expect(said()).not.toBeInTheDocument()
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
  })

  it('still says that a star was not saved while the lead is shown without it', async () => {
    const { user, api } = await shown(fourJobs())
    api.fail()
    await user.click(job1('Star'))
    await settle()

    await comeBack()

    expect(screen.getByText('That is not saved yet. Try again.')).toBeInTheDocument()
  })

  it.each([
    ['applied to', () => job1('I applied to')],
    ['passed on', () => job1('Pass on')],
  ])('says where to look for a job perhaps %s that has gone, and not to press', async (where, button) => {
    const { user, api, onMarked } = await shown(fourJobs())
    api.lose()
    api.loseStanding()
    await user.click(button())
    if (where === 'passed on') {
      await user.click(button())
    }
    await settle()
    expect(said()).toHaveTextContent('Try again')
    expect(onMarked).toHaveBeenCalledTimes(1)

    await comeBack()

    expect(titles()).toEqual(['Job 2', 'Job 3'])
    expect(said()).toHaveTextContent(
      new RegExp(
        `^${JOB_1}: We could not tell whether that was saved. Look among the jobs you ${where}.$`,
      ),
    )
  })

  it('no longer says that an undo is not known to be made once the lead is back', async () => {
    const { user, api, onMarked } = await shown(fourJobs())
    await user.click(job1('I applied to'))
    await settle()
    api.lose()
    api.loseStanding()
    await user.click(job1('Undo applying to'))
    await settle()
    expect(said()).toHaveTextContent('Try again')
    expect(onMarked).toHaveBeenCalledTimes(2)

    await comeBack()

    expect(titles()).toEqual(['Job 1', 'Job 2'])
    expect(said()).not.toBeInTheDocument()
  })

  it('says where to look for the job when an undo was not made and its lead has gone', async () => {
    const { user, api } = await shown(fourJobs())
    await user.click(job1('I applied to'))
    await settle()
    api.fail()
    await user.click(job1('Undo applying to'))
    await settle()
    expect(screen.getByText('That is not undone yet. Try again.')).toBeInTheDocument()

    await comeBack()

    expect(titles()).toEqual(['Job 2', 'Job 3'])
    expect(screen.getByRole('alert')).toHaveTextContent(
      `${JOB_1}: That had not been undone yet. Look among the jobs you applied to.`,
    )
  })

  it('has the page read nothing else again after a star', async () => {
    const { user, api, onMarked } = await shown(fourJobs())
    api.lose()
    api.loseStanding()

    await user.click(job1('Star'))
    await settle()

    expect(said()).toBeInTheDocument()
    expect(onMarked).not.toHaveBeenCalled()
  })
})

describe('a change refused as the job is no longer among the leads', () => {
  const JOB_5 = 'Job 5, Ottermere Example, Remote'

  it.each([
    ['a mark', () => screen.getByRole('button', { name: `I applied to ${JOB_5}` })],
    ['a star', () => star('Job 5, Ottermere Example')],
  ])('reads the whole list again on Show more after %s, so none is missed, and names the job', async (_, button) => {
    const { user, api } = await shown([job(5), ...fourJobs()])
    // Another tab lets the lead go as a new one comes, so the total says nothing.
    api.remove(5)
    api.add(job(6))
    await user.click(button())
    await settle()
    expect(titles()).toEqual(['Job 5', 'Job 1'])

    await user.click(more())
    await settle()

    expect(titles()).toEqual(['Job 6', 'Job 1', 'Job 2', 'Job 3'])
    expect(screen.getByRole('alert')).toHaveTextContent(
      `${JOB_5}: That was not saved: this job is no longer among your leads.`,
    )
  })
})

describe('a change answered after another list loaded', () => {
  const NOT_SAVED = 'That is not saved yet. Try again.'
  const JOB_1_STAR = 'Job 1, Ottermere Example, Remote: That had not been saved yet.'
  const JOB_1_MARK = `${JOB_1_STAR} Look among the jobs you applied to.`
  const applied = () =>
    screen.getByRole('button', { name: 'I applied to Job 1, Ottermere Example, Remote' })

  /** What each alert line says, the panel's own first. */
  const alerts = () => screen.getAllByRole('alert').map((line) => line.textContent)

  it.each([
    ['a mark', applied, JOB_1_MARK],
    ['a star', () => star('Job 1, Ottermere Example'), JOB_1_STAR],
  ])('names the job %s was not saved for when the list no longer holds it', async (_, button, gone) => {
    const { user, api } = await shown(fourJobs())
    api.fail()
    const answerChange = api.holdChange()
    await user.click(button())
    await user.type(company(), 'Harbour{Enter}')
    await settle()
    expect(titles()).toEqual(['Job 2', 'Job 4'])
    expect(alerts()).toEqual([''])

    answerChange()
    await settle()

    expect(alerts()).toEqual([gone])
    expect(screen.getByRole('status')).toHaveTextContent(/^2 leads found$/)
  })

  it('names the job once a search that was under way has taken it off the list', async () => {
    const { user, api } = await shown(fourJobs())
    api.fail()
    const answerChange = api.holdChange()
    await user.click(applied())
    api.hold()
    await user.type(company(), 'Harbour{Enter}')
    // The change may still be made, so the search is asked again after it.
    const answerSearch = api.hold()
    answerChange()
    await settle()
    expect(titles()).toEqual(['Job 1', 'Job 2'])
    expect(alerts()).toEqual(['', NOT_SAVED])

    answerSearch()
    await settle()

    expect(titles()).toEqual(['Job 2', 'Job 4'])
    expect(alerts()).toEqual([JOB_1_MARK])
  })

  it('says both when the list could not be refreshed either', async () => {
    const { user, api } = await shown(fourJobs())
    api.fail()
    const answerChange = api.holdChange()
    await user.click(applied())
    await user.type(company(), 'Harbour{Enter}')
    await settle()
    answerChange()
    await settle()

    api.fail()
    await comeBack()

    expect(alerts()).toEqual([`Could not refresh your leads. ${JOB_1_MARK}`])
  })

  it('says a star was saved, and not that the lead will move up', async () => {
    const { user, api } = await shown(fourJobs())
    const answerChange = api.holdChange()
    await user.click(star('Job 2, Harbour Example'))
    await user.type(company(), 'Harbour{Enter}')
    await settle()
    expect(screen.getByRole('status')).toHaveTextContent(/^2 leads found$/)

    answerChange()
    await settle()

    expect(screen.getByRole('status')).toHaveTextContent(/^Starred$/)
  })
})
