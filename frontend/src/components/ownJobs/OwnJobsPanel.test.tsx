import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ListedOwnJob } from '../../api/ownJobs.ts'
import { SIGN_IN_AGAIN } from '../../api/request.ts'
import { asksBeforeLeaving } from '../../test/leaving.ts'
import { ownJobAsSaid, ownJobWith } from '../../test/ownJobAnswers.ts'
import { never, type Reply } from '../../test/requests.ts'
import { dayText } from '../wording/dayText.ts'
import { OwnJobsPanel } from './OwnJobsPanel.tsx'

const clerk = vi.hoisted(() => ({ getToken: vi.fn<() => Promise<string | null>>() }))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken: clerk.getToken }),
}))

const NAMED = { posting_id: 41, title: 'Dock builder', company: 'Ottermere Example' }
const SPOKEN = 'Dock builder, Ottermere Example, Leeds'
const PIER = ownJobWith({ posting_id: 42, title: 'Pier builder' })

const reply =
  (status: number, body?: unknown): Reply =>
  () =>
    Promise.resolve(new Response(body === undefined ? null : JSON.stringify(body), { status }))

const listed = (...jobs: ListedOwnJob[]) => reply(200, { jobs, total: jobs.length })
const lost: Reply = () => Promise.reject(new TypeError('Failed to fetch'))
const GONE = reply(404, { detail: 'no such lead' })

type Replies = { list?: Reply[]; read?: Reply[]; post?: Reply[]; patch?: Reply[]; delete?: Reply[] }

/** The panel's routes: each reply once, the last again and again, and never for none. */
function service(replies: Replies) {
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    const method = (init?.method ?? 'GET').toLowerCase()
    const what = method === 'get' ? (url.includes('?') ? 'list' : 'read') : method
    const queue = replies[what as keyof Replies]
    return ((queue !== undefined && queue.length > 1 ? queue.shift() : queue?.[0]) ?? never)()
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function sent(fetchMock: ReturnType<typeof service>, method: string): [string, unknown][] {
  return fetchMock.mock.calls
    .filter(([, init]) => (init?.method ?? 'GET') === method)
    .map(([url, init]) => [url, init?.body === undefined ? undefined : JSON.parse(String(init.body))])
}

const button = (name: string) => screen.getByRole('button', { name })
const adding = () => within(screen.getByRole('form', { name: 'Add a job' }))
const correcting = () => within(screen.getByRole('form', { name: `Change ${SPOKEN}` }))

async function show(...jobs: ListedOwnJob[]): Promise<void> {
  render(<OwnJobsPanel />)
  if (jobs.length > 0) {
    await screen.findByRole('heading', { level: 3, name: jobs[0].title })
  }
}

let user: ReturnType<typeof userEvent.setup>

beforeEach(() => {
  user = userEvent.setup()
  clerk.getToken.mockReset()
  clerk.getToken.mockResolvedValue('header.payload.signature')
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('the jobs a person added', () => {
  it('says what this is for, and where a job on a site the service reads is added', () => {
    service({})

    render(<OwnJobsPanel />)

    expect(screen.getByRole('region', { name: 'Jobs you added' })).toHaveTextContent(
      'For a job from any site, a recruiter or a friend. No other person who uses this service sees what you add here. The company whose model key you use can be sent such a job, without its address, to rate it, to answer your question or to write about it. For',
    )
    expect(screen.getByRole('link', { name: 'its link' })).toHaveAttribute('href', '#links')
    expect(screen.getByLabelText('Address of the posting')).toHaveAccessibleDescription(
      'No other person who uses this service sees it, and the service never opens it. Give the posting’s public address, not a private link from an email or from an application of yours.',
    )
    expect(screen.getByText('Loading the jobs you added…')).toBeVisible()
  })

  it('says when there are none', async () => {
    service({ list: [listed()] })

    render(<OwnJobsPanel />)

    expect(await screen.findByText('None yet.')).toBeVisible()
  })

  it('names each job, with its place, its days, its address and its score', async () => {
    const job = ownJobWith({
      closed_at: '2026-12-20T12:00:00Z',
      scoring: 'scored',
      score: 4,
      fit: 81,
    })
    service({ list: [listed(job)] })

    await show(job)

    const row = screen.getByRole('listitem')
    expect(within(row).getByRole('link', { name: 'Dock builder' })).toHaveAttribute(
      'href',
      'https://jobs.example.com/41',
    )
    expect(row).toHaveTextContent('Ottermere Example · Leeds')
    expect(row).toHaveTextContent(
      `Found ${dayText('2026-12-18')} · Closed ${dayText('2026-12-20')} · Score 4 out of 5 · Fit 81 out of 100`,
    )
  })

  it('names a job without an address in words alone', async () => {
    service({ list: [listed(ownJobWith({ url: null, location: null }))] })

    await show(ownJobWith())

    expect(within(screen.getByRole('listitem')).queryByRole('link')).not.toBeInTheDocument()
    expect(screen.getByText('Ottermere Example')).toBeVisible()
  })

  const CLOSED = '2026-12-20T12:00:00Z'
  it.each<[Partial<ListedOwnJob>, string]>([
    [{ scoring: 'no_text' }, 'No text yet, so it is not rated.'],
    [{ scoring: 'no_text', closed_at: CLOSED }, 'Not rated.'],
    [{ scoring: 'not_yet' }, 'Not rated yet.'],
    [{ scoring: 'not_yet', closed_at: CLOSED }, 'Not rated, since it has closed.'],
    [
      { scoring: 'unreadable' },
      'The rating that came back could not be read. It is not rated again.',
    ],
    [{ marked: 'applied' }, 'You applied to this job.'],
    [{ marked: 'passed', scoring: 'no_text' }, 'You passed on this job.'],
    [
      { on_a_board: true, scoring: 'scored', score: 3 },
      'A job board has this job too, so your leads and your closed jobs show the board’s posting and not this one.',
    ],
  ])('says how it stands: %o', async (fields, sentence) => {
    service({ list: [listed(ownJobWith(fields))] })

    await show(ownJobWith())

    const row = screen.getByRole('listitem')
    expect(within(row).getByText(sentence)).toBeVisible()
    expect(row.textContent).toContain(sentence)
    expect(within(row).queryAllByText(/rated|applied|passed|board/)).toHaveLength(1)
  })

  it('shows more of them, a page at a time', async () => {
    const fetchMock = service({
      list: [
        reply(200, { jobs: [ownJobWith()], total: 2 }),
        reply(200, { jobs: [PIER], total: 2 }),
      ],
    })
    await show(ownJobWith())
    expect(screen.getByText('Showing 1 of 2.')).toBeVisible()

    await user.click(button('Show more of the jobs you added'))

    expect(await screen.findByRole('heading', { name: 'Pier builder' })).toBeVisible()
    expect(sent(fetchMock, 'GET').at(-1)?.[0]).toBe('/api/own-jobs?offset=1')
  })

  it('says why the list did not come, and asks again when told to', async () => {
    service({ list: [reply(500, {}), listed(ownJobWith())] })
    render(<OwnJobsPanel />)
    expect(await screen.findByText('Could not load the jobs you added.')).toBeVisible()

    await user.click(button('Retry the jobs you added'))

    expect(await screen.findByRole('heading', { name: 'Dock builder' })).toBeVisible()
    expect(screen.queryByText('Could not load the jobs you added.')).not.toBeInTheDocument()
  })
})

describe('adding a job', () => {
  it('sends only what was typed, says so, empties the form and reads the list again', async () => {
    const onChanged = vi.fn()
    const fetchMock = service({ list: [listed(), listed(ownJobWith())], post: [reply(201, NAMED)] })
    render(<OwnJobsPanel onChanged={onChanged} />)
    await screen.findByText('None yet.')

    await user.type(adding().getByLabelText('Title'), 'Dock builder')
    await user.type(adding().getByLabelText('Company'), 'Ottermere Example')
    await user.type(adding().getByLabelText('Text of the posting'), 'Build the dock.')
    await user.click(screen.getByText('Place, pay, address and days'))
    await user.type(adding().getByLabelText('Place'), 'Leeds')
    await user.selectOptions(adding().getByLabelText('Workplace'), 'Hybrid')
    await user.click(button('Add: this job'))

    expect(await screen.findByText('Job added')).toBeVisible()
    expect(sent(fetchMock, 'POST')).toEqual([
      [
        '/api/own-jobs',
        {
          title: 'Dock builder',
          company: 'Ottermere Example',
          description: 'Build the dock.',
          location: 'Leeds',
          workplace: 'hybrid',
        },
      ],
    ])
    expect(await screen.findByRole('heading', { level: 3, name: 'Dock builder' })).toBeVisible()
    expect(adding().getByLabelText('Title')).toHaveValue('')
    expect(adding().getByLabelText('Text of the posting')).toHaveValue('')
    expect(adding().getByLabelText('Workplace')).toHaveValue('')
    expect(onChanged).toHaveBeenCalledOnce()
    expect(button('Add: this job')).toHaveFocus()
    expect(asksBeforeLeaving()).toBe(false)
  })

  it('asks for the two that a job must have, beside each, and sends nothing', async () => {
    const fetchMock = service({ list: [listed()] })
    render(<OwnJobsPanel />)

    await user.type(adding().getByLabelText('Company'), '   ')
    await user.click(button('Add: this job'))

    expect(adding().getByLabelText('Title')).toHaveFocus()
    expect(adding().getByLabelText('Title')).toHaveAccessibleDescription('Give the job’s title.')
    expect(adding().getByLabelText('Title')).toBeInvalid()
    expect(adding().getByLabelText('Company')).toHaveAccessibleDescription(
      'Say which company it is at.',
    )
    expect(adding().getByRole('alert')).toHaveTextContent(
      'Nothing was saved. Look at: Title and Company.',
    )
    expect(sent(fetchMock, 'POST')).toEqual([])

    await user.type(adding().getByLabelText('Title'), 'D')
    expect(adding().getByLabelText('Title')).toBeValid()
    expect(adding().getByLabelText('Company')).toBeInvalid()
  })

  it('shows what the service refused beside its field, open, with what was typed kept', async () => {
    const says = 'An address must be a web address, which starts with https:// or http://'
    service({
      list: [listed()],
      post: [reply(422, { detail: [{ loc: ['body', 'url'], msg: says }] })],
    })
    render(<OwnJobsPanel />)
    const folded = screen.getByText('Place, pay, address and days').closest('details')
    expect(folded).not.toHaveAttribute('open')
    await user.click(screen.getByText('Place, pay, address and days'))
    await user.type(adding().getByLabelText('Title'), 'Dock builder')
    await user.type(adding().getByLabelText('Company'), 'Ottermere Example')
    await user.type(adding().getByLabelText('Address of the posting'), 'jobs.example.com')
    await user.click(screen.getByText('Place, pay, address and days'))
    await waitFor(() => {
      expect(folded).not.toHaveAttribute('open')
    })

    await user.click(button('Add: this job'))

    const address = adding().getByLabelText('Address of the posting')
    await waitFor(() => {
      expect(address).toHaveFocus()
    })
    expect(folded).toHaveAttribute('open')
    expect(address).toHaveAccessibleDescription(expect.stringContaining(`${says}.`))
    expect(address).toHaveValue('jobs.example.com')
    expect(adding().getByLabelText('Title')).toHaveValue('Dock builder')
    expect(asksBeforeLeaving()).toBe(true)
  })

  it('says which job they have already, with what was typed kept', async () => {
    const detail = 'You already added this job: Dock builder at Ottermere Example.'
    service({ list: [listed()], post: [reply(409, { detail, first: NAMED })] })
    render(<OwnJobsPanel />)
    await user.type(adding().getByLabelText('Title'), 'Dock builder')
    await user.type(adding().getByLabelText('Company'), 'Ottermere Example')

    await user.click(button('Add: this job'))

    expect(await adding().findByText(detail)).toBeVisible()
    expect(adding().getByLabelText('Title')).toHaveValue('Dock builder')
  })

  it('says that it cannot tell, and that adding it again is safe, when no answer came', async () => {
    const onChanged = vi.fn()
    const fetchMock = service({ list: [listed()], post: [lost] })
    render(<OwnJobsPanel onChanged={onChanged} />)
    await screen.findByText('None yet.')
    await user.type(adding().getByLabelText('Title'), 'Dock builder')
    await user.type(adding().getByLabelText('Company'), 'Ottermere Example')

    await user.click(button('Add: this job'))

    expect(
      await adding().findByText(
        'Could not tell whether the job was added. Add it again: a job that you have already is refused, and never added twice.',
      ),
    ).toBeVisible()
    expect(adding().getByLabelText('Title')).toHaveValue('Dock builder')
    expect(sent(fetchMock, 'GET')).toHaveLength(2)
    expect(onChanged).toHaveBeenCalledOnce()
  })

  it('refuses a day to come, which the service cannot tell from today', async () => {
    vi.useFakeTimers({ now: new Date(2026, 11, 30, 9), toFake: ['Date'] })
    const fetchMock = service({ list: [listed()] })
    render(<OwnJobsPanel />)
    await user.type(adding().getByLabelText('Title'), 'Dock builder')
    await user.type(adding().getByLabelText('Company'), 'Ottermere Example')
    await user.click(screen.getByText('Place, pay, address and days'))
    await user.type(adding().getByLabelText('Day you found it'), '2026-12-31')

    await user.click(button('Add: this job'))

    expect(adding().getByLabelText('Day you found it')).toHaveAccessibleDescription(
      'Left empty, it is today. That day is after today. Choose today or a day before it.',
    )
    expect(sent(fetchMock, 'POST')).toEqual([])
  })

  it('does not drop a day that is half typed', async () => {
    const fetchMock = service({ list: [listed()] })
    render(<OwnJobsPanel />)
    await user.type(adding().getByLabelText('Title'), 'Dock builder')
    await user.type(adding().getByLabelText('Company'), 'Ottermere Example')
    const day = adding().getByLabelText('Day it was published')
    Object.defineProperty(day, 'validity', { value: { badInput: true } })

    await user.click(button('Add: this job'))

    expect(day).toHaveAccessibleDescription('Type the whole day, or clear the field.')
    expect(sent(fetchMock, 'POST')).toEqual([])
  })

  it('says how long the text is, and by how much too long before it is sent', async () => {
    const fetchMock = service({ list: [listed()] })
    render(<OwnJobsPanel />)
    await user.type(adding().getByLabelText('Title'), 'Dock builder')
    await user.type(adding().getByLabelText('Company'), 'Ottermere Example')
    const text = adding().getByLabelText('Text of the posting')
    await user.click(text)
    await user.paste('a'.repeat(24_001))
    expect(text).toHaveAccessibleDescription(expect.stringContaining('24,001 of 24,000 characters'))

    await user.click(button('Add: this job'))

    expect(text).toHaveAccessibleDescription(expect.stringContaining('1 character too long'))
    expect(text).toHaveFocus()
    expect(sent(fetchMock, 'POST')).toEqual([])
  })

  it('leaves focus where the person has gone when a refusal comes', async () => {
    let refuse: (answer: Response) => void = () => {}
    const post = () => new Promise<Response>((resolve) => (refuse = resolve))
    service({ list: [listed(ownJobWith())], post: [post] })
    await show(ownJobWith())
    await user.type(adding().getByLabelText('Title'), 'Dock builder')
    await user.type(adding().getByLabelText('Company'), 'Ottermere Example')
    await user.click(button('Add: this job'))
    button(`Change ${SPOKEN}`).focus()

    await act(async () => {
      refuse(
        new Response(JSON.stringify({ detail: [{ loc: ['body', 'title'], msg: 'No' }] }), {
          status: 422,
        }),
      )
    })

    expect(await adding().findByText('No.')).toBeVisible()
    expect(button(`Change ${SPOKEN}`)).toHaveFocus()
  })
})

describe('correcting a job', () => {
  async function open(replies: Replies, job = ownJobAsSaid()) {
    const fetchMock = service({ list: [listed(ownJobWith())], read: [reply(200, job)], ...replies })
    await show(ownJobWith())
    await user.click(button(`Change ${SPOKEN}`))
    await screen.findByRole('form', { name: `Change ${SPOKEN}` })
    return fetchMock
  }

  it('fills the form from a fresh read, open where something is folded', async () => {
    const fetchMock = await open({})

    const form = correcting()
    expect(form.getByLabelText('Title')).toHaveFocus()
    const held = [
      ['Title', 'Dock builder'],
      ['Company', 'Ottermere Example'],
      ['Text of the posting', 'Build the dock.\n\nBring your own hammer.'],
      ['Place', 'Leeds'],
      ['Workplace', 'hybrid'],
      ['Pay, in the posting’s own words', '£50,000 a year'],
      ['Address of the posting', 'https://jobs.example.com/41'],
      ['Day it was published', '2026-12-11'],
      ['Day you found it', '2026-12-18'],
    ]
    expect(held.map(([label]) => [label, form.getByLabelText<HTMLInputElement>(label).value])).toEqual(
      held,
    )
    expect(form.getByText('Place, pay, address and days').closest('details')).toHaveAttribute('open')
    expect(sent(fetchMock, 'GET').at(-1)?.[0]).toBe('/api/own-jobs/41')
    expect(asksBeforeLeaving()).toBe(false)
  })

  it('sends only what changed, null for what was emptied, and goes back to the job', async () => {
    const fetchMock = await open({
      // The new title is there before the list is read again.
      list: [listed(ownJobWith()), never],
      patch: [reply(200, { ...NAMED, title: 'Pier builder' })],
    })
    const form = correcting()
    await user.clear(form.getByLabelText('Title'))
    await user.type(form.getByLabelText('Title'), 'Pier builder')
    await user.clear(form.getByLabelText('Place'))
    await user.selectOptions(form.getByLabelText('Workplace'), 'Not said')

    await user.click(button(`Save: ${SPOKEN}`))

    expect(await screen.findByText('Saved')).toBeVisible()
    expect(sent(fetchMock, 'PATCH')).toEqual([
      ['/api/own-jobs/41', { title: 'Pier builder', location: null, workplace: null }],
    ])
    expect(screen.queryByRole('form', { name: /^Change/ })).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 3, name: 'Pier builder' })).toHaveFocus()
  })

  it('asks nothing when nothing was changed', async () => {
    const fetchMock = await open({})

    await user.click(button(`Save: ${SPOKEN}`))

    expect(await screen.findByText('Nothing was changed')).toBeVisible()
    expect(sent(fetchMock, 'PATCH')).toEqual([])
  })

  it.each([
    [true, 'Title', true],
    [true, 'Pay, in the posting’s own words', true],
    [true, 'Address of the posting', false],
    [false, 'Title', false],
  ])(
    'says before the save that a job sent to be rated is not rated again: %s, %s',
    async (rated, label, says) => {
      await open({}, ownJobAsSaid({ rated }))
      const told = /is not sent again\. Its rating stays/
      expect(screen.queryByText(told)).not.toBeInTheDocument()

      await user.type(correcting().getByLabelText(label), 's')

      expect(screen.queryAllByText(told)).toHaveLength(says ? 1 : 0)
    },
  )

  it('never refuses a day that it came with, and refuses to be without the day it was found', async () => {
    vi.useFakeTimers({ now: new Date(2026, 11, 17, 9), toFake: ['Date'] })
    const fetchMock = await open({ patch: [reply(200, NAMED)] })
    await user.type(correcting().getByLabelText('Title'), 's')
    await user.click(button(`Save: ${SPOKEN}`))
    expect(await screen.findByText('Saved')).toBeVisible()
    expect(sent(fetchMock, 'PATCH')).toHaveLength(1)

    await user.click(button(`Change ${SPOKEN}`))
    await user.clear(await correcting().findByLabelText('Day you found it'))
    await user.click(button(`Save: ${SPOKEN}`))

    expect(correcting().getByLabelText('Day you found it')).toHaveAccessibleDescription(
      'Choose the day you found it.',
    )
    expect(sent(fetchMock, 'PATCH')).toHaveLength(1)
  })

  it.each([
    ['no answer', lost, 'Could not tell whether that was saved. Save it again: it is safe to press twice.'],
    ['a fault', reply(500, {}), 'Could not tell whether that was saved. Save it again: it is safe to press twice.'],
    ['a sign-in that ended', reply(401, {}), SIGN_IN_AGAIN],
    ['the job gone', GONE, 'This job was removed somewhere else, so it can no longer be changed.'],
  ])('keeps what was typed after %s, and says how it stands', async (_what, patch, says) => {
    await open({ patch: [patch] })
    await user.type(correcting().getByLabelText('Title'), 's')

    await user.click(button(`Save: ${SPOKEN}`))

    expect(await correcting().findByText(says)).toBeVisible()
    expect(correcting().getByLabelText('Title')).toHaveValue('Dock builders')
    expect(asksBeforeLeaving()).toBe(true)
  })

  it('goes back to the job when cancelled, with nothing sent', async () => {
    const fetchMock = await open({})
    await user.type(correcting().getByLabelText('Title'), 's')

    await user.click(button(`Cancel: ${SPOKEN}`))

    expect(screen.queryByRole('form', { name: /^Change/ })).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 3, name: 'Dock builder' })).toHaveFocus()
    expect(sent(fetchMock, 'PATCH')).toEqual([])
    expect(asksBeforeLeaving()).toBe(false)
  })

  it('keeps the job on the page while its form holds words, though others came before it', async () => {
    const newer = reply(200, { jobs: [PIER], total: 2 })
    const older = reply(200, { jobs: [ownJobWith()], total: 2 })
    const first = reply(200, { jobs: [ownJobWith()], total: 1 })
    service({ list: [first, newer, older], read: [reply(200, ownJobAsSaid())] })
    const { rerender } = render(<OwnJobsPanel changes={0} />)
    await user.click(await screen.findByRole('button', { name: `Change ${SPOKEN}` }))
    await user.type(await screen.findByDisplayValue('Dock builder'), 's')

    rerender(<OwnJobsPanel changes={1} />)

    expect(await screen.findByRole('heading', { name: 'Pier builder' })).toBeVisible()
    expect(correcting().getByLabelText('Title')).toHaveValue('Dock builders')
  })

  it.each([
    ['could not be read', reply(500, {}), 'Could not load this job. Try again.'],
    ['has gone', GONE, 'This job was removed somewhere else, so it can no longer be changed.'],
  ])('says so beside a job that %s', async (_what, read, says) => {
    service({ list: [listed(ownJobWith())], read: [read] })
    await show(ownJobWith())

    await user.click(button(`Change ${SPOKEN}`))

    expect(await within(screen.getByRole('listitem')).findByText(says)).toBeVisible()
  })

  it('keeps the words typed over a job that is removed in another tab', async () => {
    service({ list: [listed(ownJobWith(), PIER), listed(PIER)], read: [reply(200, ownJobAsSaid())] })
    const { rerender } = render(<OwnJobsPanel changes={0} />)
    await screen.findByRole('heading', { level: 3, name: 'Dock builder' })
    await user.click(button(`Change ${SPOKEN}`))
    await screen.findByRole('form', { name: `Change ${SPOKEN}` })
    await user.type(correcting().getByLabelText('Title'), ' and mender')
    rerender(<OwnJobsPanel changes={1} />)

    expect(await screen.findByText(/^This job is not in this list any more/)).toBeVisible()
    expect(correcting().getByLabelText('Title')).toHaveValue('Dock builder and mender')
    expect(screen.getByText('Showing 1 of 1.')).toBeVisible()

    await user.click(button(`Cancel: ${SPOKEN}`))
    await waitFor(() => {
      expect(screen.queryByRole('heading', { level: 3, name: 'Dock builder' })).toBeNull()
    })
  })
})

describe('closing a job', () => {
  beforeEach(() => {
    vi.useFakeTimers({ now: new Date(2026, 11, 30, 9), toFake: ['Date'] })
  })

  it('asks for the day, which is today until they say, and sends it', async () => {
    const fetchMock = service({ list: [listed(ownJobWith())], patch: [reply(200, NAMED)] })
    await show(ownJobWith())

    await user.click(button(`Close ${SPOKEN}`))
    const day = screen.getByLabelText('Day it closed')
    expect(day).toHaveValue('2026-12-30')
    expect(day).toHaveFocus()
    await user.clear(day)
    await user.type(day, '2026-12-28')
    await user.click(button(`Close it: ${SPOKEN}`))

    expect(await screen.findByText('Saved')).toBeVisible()
    expect(sent(fetchMock, 'PATCH')).toEqual([['/api/own-jobs/41', { closed_on: '2026-12-28' }]])
    expect(screen.queryByLabelText('Day it closed')).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 3 })).toHaveFocus()
  })

  it.each([
    ['', 'Choose the day it closed.'],
    ['2026-12-31', 'That day is after today. Choose today or a day before it.'],
  ])('sends nothing for the day "%s"', async (typed, says) => {
    const fetchMock = service({ list: [listed(ownJobWith())] })
    await show(ownJobWith())
    await user.click(button(`Close ${SPOKEN}`))
    const day = screen.getByLabelText('Day it closed')
    await user.clear(day)
    if (typed !== '') {
      await user.type(day, typed)
    }

    await user.click(button(`Close it: ${SPOKEN}`))

    expect(day).toHaveAccessibleDescription(says)
    expect(sent(fetchMock, 'PATCH')).toEqual([])
  })

  it('opens it again with one press', async () => {
    const closed = ownJobWith({ closed_at: '2026-12-20T12:00:00Z' })
    const fetchMock = service({
      list: [listed(closed), listed(ownJobWith())],
      patch: [reply(200, NAMED)],
    })
    await show(closed)

    await user.click(button(`Open again: ${SPOKEN}`))

    expect(await screen.findByRole('button', { name: `Close ${SPOKEN}` })).toBeVisible()
    expect(sent(fetchMock, 'PATCH')).toEqual([['/api/own-jobs/41', { closed_on: null }]])
    expect(screen.getByRole('heading', { level: 3 })).toHaveFocus()
  })
})

describe('removing a job', () => {
  async function ask(replies: Replies, onChanged = () => {}) {
    const fetchMock = service({ list: [listed(ownJobWith(), PIER), listed(PIER)], ...replies })
    render(<OwnJobsPanel onChanged={onChanged} />)
    await user.click(await screen.findByRole('button', { name: `Remove ${SPOKEN}` }))
    return fetchMock
  }

  it('asks first, says what goes, and moves to the next job once it is gone', async () => {
    const onChanged = vi.fn()
    const fetchMock = await ask({ delete: [reply(204)] }, onChanged)
    expect(
      screen.getByText(
        'Remove this job? Its rating goes with it, and so does any mark, star, note or document that you put on it, and anything written about it.',
      ),
    ).toBeVisible()
    expect(button(`Keep it: ${SPOKEN}`)).toHaveFocus()
    expect(sent(fetchMock, 'DELETE')).toEqual([])

    await user.click(button(`Remove it: ${SPOKEN}`))

    expect(await screen.findByText('Job removed')).toBeVisible()
    expect(sent(fetchMock, 'DELETE')).toEqual([['/api/own-jobs/41', undefined]])
    expect(screen.queryByRole('heading', { name: 'Dock builder' })).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Pier builder' })).toHaveFocus()
    expect(onChanged).toHaveBeenCalledOnce()
  })

  it('keeps it when told to', async () => {
    const fetchMock = await ask({})

    await user.click(button(`Keep it: ${SPOKEN}`))

    expect(screen.getByRole('heading', { name: 'Dock builder' })).toHaveFocus()
    expect(sent(fetchMock, 'DELETE')).toEqual([])
  })

  it('asks again with how many updates would go, and then says that number', async () => {
    const refusal = reply(409, { detail: 'Nothing was removed.', updates: 2 })
    const fetchMock = await ask({ delete: [refusal, reply(204)] })
    await user.click(button(`Remove it: ${SPOKEN}`))
    expect(await screen.findByText(/^Remove this job\? Your application to it has 2 updates\. They go with it/)).toBeVisible()
    expect(button(`Keep it: ${SPOKEN}`)).toHaveFocus()

    await user.click(button(`Remove it: ${SPOKEN}`))

    expect(await screen.findByText('Job removed')).toBeVisible()
    expect(sent(fetchMock, 'DELETE').map(([url]) => url)).toEqual([
      '/api/own-jobs/41',
      '/api/own-jobs/41?losing=2',
    ])
  })

  it.each<[string, Replies, string, number]>([
    ['gone', { read: [GONE] }, 'Job removed', 1],
    ['there', { read: [reply(200, ownJobAsSaid())] }, 'Could not remove the job. Try again.', 0],
    [
      'not known',
      { read: [lost] },
      'Could not tell whether the job was removed. Try again: it is safe to press twice.',
      1,
    ],
  ])('looks after an answer that was lost, and finds it %s', async (_how, read, says, told) => {
    const onChanged = vi.fn()
    await ask({ delete: [lost], ...read }, onChanged)

    await user.click(button(`Remove it: ${SPOKEN}`))

    expect(await screen.findByText(says)).toBeVisible()
    // The other lists of jobs may show one that has gone.
    expect(onChanged).toHaveBeenCalledTimes(told)
  })
})
