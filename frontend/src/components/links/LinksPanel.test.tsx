import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Link } from '../../api/links.ts'
import { RELOAD } from '../../api/request.ts'
import { linkWith, linksAnswer, openLink } from '../../test/linkAnswers.ts'
import { never, type Reply } from '../../test/requests.ts'
import { LinksPanel } from './LinksPanel.tsx'

const clerk = vi.hoisted(() => ({ getToken: vi.fn<() => Promise<string | null>>() }))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken: clerk.getToken }),
}))

const ADDRESS = 'https://job-boards.greenhouse.io/ottermere/jobs/1001?gh_src=campaign'
const NUMBERED = 'Job 1001 on the Greenhouse board ottermere'
const REFUSAL = 'That is not the address of one job.'
const TOO_MANY = 'You have added as many jobs as you can for now.'
const ADD_FAILED = 'Could not add the job. Try again.'
const REMOVE_FAILED = 'Could not remove the job. Try again.'
const ADD_UNSURE =
  'Could not tell whether the job was added. Try again: it is safe to add it twice.'
const REMOVE_UNSURE =
  'Could not tell whether the job was removed. Try again: it is safe to press twice.'
const SIGN_IN_AGAIN = 'The service did not accept your sign-in. Sign in again.'
const NOT_LOADED = 'Could not load your links.'
const NOT_REFRESHED = 'Could not refresh your links.'

// The panel's routes, answered by method: each reply once, the last one again and
// again, and never for a method the test does not answer.
function service(replies: { get?: Reply[]; post?: Reply[]; delete?: Reply[] }) {
  const fetchMock = vi.fn((_url: string, init?: RequestInit) => {
    const method = (init?.method ?? 'GET').toLowerCase() as keyof typeof replies
    const queue = replies[method]
    const reply = queue !== undefined && queue.length > 1 ? queue.shift() : queue?.[0]
    return (reply ?? never)()
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function listed(...links: Link[]): Reply {
  return () => linksAnswer(200, { links })
}

const broken: Reply = () => linksAnswer(500, { detail: 'no' })
const removed: Reply = () => Promise.resolve(new Response(null, { status: 204 }))

function heldReply() {
  let give: (response: Promise<Response>) => void = () => {}
  const waiting = new Promise<Response>((resolve) => {
    give = resolve
  })
  return { reply: () => waiting, give: (response: Promise<Response>) => act(async () => give(response)) }
}

function callsWith(fetchMock: ReturnType<typeof service>, method: string) {
  return fetchMock.mock.calls.filter(([, init]) => (init?.method ?? 'GET') === method)
}

function addressInput(): HTMLInputElement {
  return screen.getByLabelText<HTMLInputElement>('Job address')
}

function button(name: string): HTMLElement {
  return screen.getByRole('button', { name })
}

async function add(user: ReturnType<typeof userEvent.setup>, text = ADDRESS): Promise<void> {
  await user.type(addressInput(), text)
  await user.click(button('Add'))
}

describe('LinksPanel', () => {
  beforeEach(() => {
    clerk.getToken.mockReset()
    clerk.getToken.mockResolvedValue('header.payload.signature')
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('says it is loading, what to paste, when boards are read and what scoring needs', () => {
    service({})

    render(<LinksPanel />)

    expect(screen.getByRole('heading', { level: 2, name: 'Add a job by its link' })).toBeVisible()
    expect(screen.getByRole('status')).toHaveTextContent('Loading your links…')
    expect(screen.getByText(/Greenhouse, Lever or Ashby/)).toHaveTextContent('read once a day')
    expect(screen.getByText(/^Paste the whole address/)).toHaveTextContent(
      'Paste the whole address of a job on Greenhouse, Lever or Ashby, which starts with https://.',
    )
    expect(screen.getByText(/working model key/)).toHaveTextContent(
      'Jobs are scored once you have saved a working model key and a target title, though they may wait until your profile has gone half an hour without a change; past the limit for 24 hours, they wait for a later run.',
    )
  })

  it('says when nothing has been added', async () => {
    service({ get: [listed()] })

    render(<LinksPanel />)

    expect(await screen.findByText('No jobs added yet.')).toBeVisible()
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
  })

  it.each([
    [linkWith(), 'Waiting for its board to be read.'],
    [openLink(), 'Open. Not scored yet.'],
    [openLink({ scoring: 'scored', score: 2, reason: 'Asks for welding.' }), 'Open, and scored.'],
    [
      openLink({ scoring: 'unreadable' }),
      'Open, but the score that came back could not be read. It is not scored again.',
    ],
    [{ ...openLink(), state: 'closed' as const }, 'Closed. Its board no longer lists it.'],
    [linkWith({ state: 'not_listed' }), 'Not found. Its board was read and does not list this job.'],
    [linkWith({ state: 'not_reached' }), 'Its board could not be read yet. It is tried again each day. Check the address if this lasts.'],
  ])('says how each link stands in a plain sentence (%#)', async (link, sentence) => {
    service({ get: [listed(link)] })

    render(<LinksPanel />)

    expect(await screen.findByText(sentence)).toBeVisible()
  })

  it('shows the score and the fit as the leads do, with the reason under them', async () => {
    const scored = { scoring: 'scored', score: 2, reason: 'Asks for welding.', fit: 35 } as const
    service({ get: [listed(openLink(scored), { ...openLink({ ...scored, score: 4, fit: null }), id: 3, state: 'closed' })] })

    render(<LinksPanel />)

    const [open, closed] = await screen.findAllByRole('listitem')
    expect(within(open).getByText('Score 2 out of 5').parentElement).toHaveTextContent(
      /^Score 2 out of 5 · Fit 35 out of 100$/,
    )
    expect(within(open).getByText('Asks for welding.')).toBeVisible()
    // Once closed it is in no other list, so its score is still said here.
    expect(within(closed).getByText('Score 4 out of 5').parentElement).toHaveTextContent(/^Score 4 out of 5$/)
  })

  it('says beside the list what removing a job does, and not while there is no job', async () => {
    const said =
      'A job you remove keeps its score. It leaves your leads with the rest of its board, unless you added ' +
      'another job from it or the job board follows that board for everyone.'
    service({ get: [listed(openLink()), listed()], delete: [removed] })
    const user = userEvent.setup()

    render(<LinksPanel />)

    expect(await screen.findByText(said)).toBeVisible()
    await user.click(screen.getByRole('button', { name: /^Remove / }))
    expect(await screen.findByText('No jobs added yet.')).toBeVisible()
    expect(screen.queryByText(said)).toBeNull()
  })

  it('says no score for a job that has none', async () => {
    service({ get: [listed(openLink())] })

    render(<LinksPanel />)

    expect(await screen.findByText('Open. Not scored yet.')).toBeVisible()
    expect(screen.queryByText(/out of/)).toBeNull()
  })

  it.each([
    [
      'applied to',
      { marked: 'applied', scoring: 'scored', score: 4, reason: 'A close match.' },
      'You applied to this job.',
      'Open, and scored.',
    ],
    [
      'passed on and never scored',
      { marked: 'passed', scoring: 'not_yet' },
      'You passed on this job.',
      'Open. Not scored, since you marked it.',
    ],
  ] as const)('says how a job %s is marked, and whether it was scored', async (_name, posting, sentence, standing) => {
    service({ get: [listed(openLink(posting))] })

    render(<LinksPanel />)

    expect(await screen.findByText(sentence)).toBeInTheDocument()
    expect(screen.getByText(standing)).toBeInTheDocument()
  })

  it("shows a listed job by its title, linked to the board's own address", async () => {
    service({ get: [listed(openLink(), linkWith({ id: 3, source: 'ashby', external_id: 'ab-12' }))] })

    render(<LinksPanel />)

    const link = await screen.findByRole('link', { name: 'Harbour Engineer' })
    expect(link).toHaveAttribute('href', 'https://jobs.example.com/1001')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
    expect(screen.getByText('Ottermere Example · Remote')).toBeVisible()
    // One no board has given yet is named by what is known, and links nowhere.
    expect(screen.getByRole('heading', { name: 'Job ab-12 on the Ashby board ottermere' })).toBeVisible()
    expect(within(screen.getByRole('list')).getAllByRole('link')).toHaveLength(1)
  })

  it('does not link to an address that is not a web page', async () => {
    service({ get: [listed(openLink({ url: 'javascript:alert(1)' }))] })

    render(<LinksPanel />)

    expect(await screen.findByText('Harbour Engineer')).toBeVisible()
    expect(within(screen.getByRole('list')).queryByRole('link')).toBeNull()
  })

  it('says who else gets leads from the board of a pasted link', () => {
    service({})

    render(<LinksPanel />)

    expect(screen.getByText(/^Paste the whole address/)).toHaveTextContent(
      'Boards are read once a day, so the job shows its details after the next reading. The other jobs on its board can become leads too, for you and for others who pasted a link to a job on it, or for everyone if the job board follows that board already.',
    )
  })

  it('says where to add a job from any other site', () => {
    service({})

    render(<LinksPanel />)

    expect(screen.getByRole('link', { name: 'Jobs you added' })).toHaveAttribute(
      'href',
      '#jobs-you-added',
    )
  })

  it('adds a job, shows it first, empties the input and reads the list again', async () => {
    const user = userEvent.setup()
    const other = linkWith({ id: 3, external_id: '3003' })
    const fetchMock = service({
      get: [listed(other), never],
      post: [() => linksAnswer(201, linkWith())],
    })
    render(<LinksPanel />)
    await screen.findByRole('list')

    await add(user)

    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent('Job added')
    })
    const names = screen.getAllByRole('heading', { level: 3 }).map(({ textContent }) => textContent)
    expect(names).toEqual([NUMBERED, 'Job 3003 on the Greenhouse board ottermere'])
    expect(addressInput()).toHaveValue('')
    const [sent] = callsWith(fetchMock, 'POST')
    expect(sent?.[1]?.body).toBe(JSON.stringify({ address: ADDRESS }))
    expect(callsWith(fetchMock, 'GET')).toHaveLength(2)
    expect(document.body).not.toHaveTextContent('campaign')
  })

  it('says a job already there is there, and lists it once', async () => {
    const user = userEvent.setup()
    service({ get: [listed(linkWith())], post: [() => linksAnswer(200, linkWith())] })
    render(<LinksPanel />)
    await screen.findByRole('list')

    await add(user)

    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent('That job is already in your links')
    })
    expect(screen.getAllByRole('listitem')).toHaveLength(1)
  })

  it.each([
    ['a refusal of it, in its own words,', () => linksAnswer(422, { detail: REFUSAL, reason: 'not-a-job-address' }), REFUSAL, true],
    ['that there are too many links', () => linksAnswer(409, { detail: TOO_MANY, reason: 'too-many-links' }), TOO_MANY, false],
    ['that too many were added today', () => linksAnswer(429, { detail: TOO_MANY, reason: 'too-many-today' }), TOO_MANY, false],
    ['no answer', broken, ADD_UNSURE, false],
    ['a sign-in that has ended', () => linksAnswer(401, { detail: 'sign-in required' }), SIGN_IN_AGAIN, false],
  ])('says %s beside the input, keeps what was typed, and calls the address wrong only when that is why', async (_name, reply, sentence, wrong) => {
    const user = userEvent.setup()
    service({ get: [listed()], post: [reply] })
    render(<LinksPanel />)

    await add(user)

    expect(await screen.findByText(sentence)).toBeVisible()
    expect(addressInput()).toHaveValue(ADDRESS)
    expect(addressInput()).toHaveFocus()
    expect(addressInput()).toHaveAttribute('aria-invalid', String(wrong))
    expect(addressInput()).toHaveAccessibleDescription(sentence)
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
  })

  it('asks for the page to be loaded again when it cannot read whether a job was added', async () => {
    const user = userEvent.setup()
    service({ get: [listed(), () => Promise.resolve(Response.json({ links: 'none' }))], post: [broken] })
    render(<LinksPanel />)

    await add(user)

    expect(await screen.findByText(RELOAD)).toBeVisible()
    expect(addressInput()).toHaveValue(ADDRESS)
  })

  it('keeps saying that a job was added while the Enter that added it is held down', async () => {
    const user = userEvent.setup()
    const fetchMock = service({
      get: [listed(), listed(linkWith())],
      post: [() => linksAnswer(201, linkWith())],
    })
    render(<LinksPanel />)
    await user.type(addressInput(), ADDRESS)

    // The answer comes while it is held, since the page has time between two repeats.
    await user.keyboard('{Enter>30/}')

    expect(addressInput()).toHaveFocus()
    expect(screen.getByRole('status')).toHaveTextContent('Job added')
    expect(addressInput()).toHaveAttribute('aria-invalid', 'false')
    expect(callsWith(fetchMock, 'POST')).toHaveLength(1)
  })

  it('sends nothing when nothing was pasted', async () => {
    const user = userEvent.setup()
    const fetchMock = service({ get: [listed()] })
    render(<LinksPanel />)

    await user.click(button('Add'))

    expect(addressInput()).toHaveAccessibleDescription('Paste the job’s address first.')
    expect(addressInput()).toBeInvalid()
    expect(callsWith(fetchMock, 'POST')).toHaveLength(0)
  })

  // So many characters that the service would refuse the request unread, with no
  // sentence of its own to show.
  it('says that an address is too long, and sends none of it', async () => {
    const user = userEvent.setup()
    const fetchMock = service({ get: [listed()] })
    render(<LinksPanel />)

    await user.click(addressInput())
    await user.paste(ADDRESS.padEnd(70_000, 'x'))
    await user.click(button('Add'))

    expect(addressInput()).toHaveAccessibleDescription(
      "That address is too long. Paste only the job's own address, up to 2048 characters.",
    )
    expect(addressInput()).toBeInvalid()
    expect(addressInput()).toHaveFocus()
    expect(callsWith(fetchMock, 'POST')).toHaveLength(0)
  })

  it('sends an address of the most characters the service takes', async () => {
    const user = userEvent.setup()
    const longest = ADDRESS.padEnd(2048, 'x')
    const fetchMock = service({ get: [listed()] })
    render(<LinksPanel />)

    await user.click(addressInput())
    await user.paste(longest)
    await user.click(button('Add'))

    const [sent] = callsWith(fetchMock, 'POST')
    expect(sent?.[1]?.body).toBe(JSON.stringify({ address: longest }))
  })

  it('holds its buttons while an add runs, and sends it once', async () => {
    const user = userEvent.setup()
    const fetchMock = service({ get: [listed(linkWith())] })
    render(<LinksPanel />)
    await screen.findByRole('list')

    await add(user)
    await user.click(button('Add'))
    await user.click(button(`Remove ${NUMBERED}`))

    expect(screen.getByRole('status')).toHaveTextContent('Adding the job…')
    for (const held of [button('Add'), button(`Remove ${NUMBERED}`)]) {
      expect(held).toHaveAttribute('aria-disabled', 'true')
      expect(held).not.toBeDisabled()
    }
    expect(callsWith(fetchMock, 'POST')).toHaveLength(1)
    expect(callsWith(fetchMock, 'DELETE')).toHaveLength(0)
  })

  it('gives up on an add that never answers, and keeps what was typed', async () => {
    vi.useFakeTimers()
    service({ get: [listed()] })
    render(<LinksPanel />)
    await act(() => vi.advanceTimersByTimeAsync(0))
    fireEvent.change(addressInput(), { target: { value: ADDRESS } })
    fireEvent.click(button('Add'))

    await act(() => vi.advanceTimersByTimeAsync(5_000))

    expect(screen.getByText(ADD_UNSURE)).toBeVisible()
    expect(addressInput()).toHaveValue(ADDRESS)
  })

  it('never shows a read sent before an add, whose list does not hold it', async () => {
    const user = userEvent.setup()
    const early = heldReply()
    service({
      get: [early.reply, listed(linkWith())],
      post: [() => linksAnswer(201, linkWith())],
    })
    render(<LinksPanel />)

    await add(user)
    expect(await screen.findByRole('heading', { name: NUMBERED })).toBeVisible()
    await early.give(linksAnswer(200, { links: [] }))

    expect(screen.getByRole('heading', { name: NUMBERED })).toBeVisible()
  })

  it('removes a job by a button that names it, and puts focus on the heading', async () => {
    const user = userEvent.setup()
    const fetchMock = service({
      get: [listed(openLink(), linkWith({ id: 3, external_id: '3003' })), never],
      delete: [removed],
    })
    render(<LinksPanel />)
    await screen.findByRole('list')

    await user.click(button('Remove Harbour Engineer, Ottermere Example, Remote'))

    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent('Job removed')
    })
    expect(callsWith(fetchMock, 'DELETE').map(([url]) => url)).toEqual(['/api/links/7'])
    expect(within(screen.getByRole('list')).getAllByRole('listitem')).toHaveLength(1)
    expect(screen.queryByText('Harbour Engineer')).toBeNull()
    expect(screen.getByRole('heading', { level: 2 })).toHaveFocus()
  })

  it('keeps a job whose removal failed, says so, and keeps what was typed', async () => {
    const user = userEvent.setup()
    service({ get: [listed(linkWith())], delete: [broken] })
    render(<LinksPanel />)
    await screen.findByRole('list')
    await user.type(addressInput(), ADDRESS)

    await user.click(button(`Remove ${NUMBERED}`))

    expect(await screen.findByText(REMOVE_FAILED)).toBeVisible()
    expect(screen.getByRole('heading', { name: NUMBERED })).toBeVisible()
    expect(button(`Remove ${NUMBERED}`)).toHaveFocus()
    expect(addressInput()).toHaveValue(ADDRESS)
  })

  it.each([
    ['in the service’s own words', () => linksAnswer(401, { detail: 'Not authenticated' })],
    ['by what stands before it', () => Promise.resolve(new Response('<html>', { status: 401 }))],
  ])('says to sign in again when a change is refused for the sign-in, %s', async (_whose, ended) => {
    const user = userEvent.setup()
    service({ get: [listed(linkWith())], post: [ended], delete: [ended] })
    render(<LinksPanel />)
    await screen.findByRole('list')

    await add(user)
    expect(await screen.findByText(SIGN_IN_AGAIN)).toBeVisible()
    expect(addressInput()).toHaveValue(ADDRESS)

    await user.click(button(`Remove ${NUMBERED}`))
    // The add's line went with the press, so this one is the removal's.
    const [, removal] = screen.getAllByRole('alert')
    await waitFor(() => {
      expect(removal).toHaveTextContent(SIGN_IN_AGAIN)
    })
    expect(screen.getAllByText(SIGN_IN_AGAIN)).toHaveLength(1)
  })

  it('says a removal failed though the list could not be refreshed either, and goes on saying it', async () => {
    const user = userEvent.setup()
    service({ get: [listed(linkWith()), broken, listed(linkWith())], delete: [broken] })
    render(<LinksPanel />)
    await screen.findByRole('list')
    fireEvent(document, new Event('visibilitychange'))
    const refresh = await screen.findByText(NOT_REFRESHED)

    await user.click(button(`Remove ${NUMBERED}`))

    const removal = await screen.findByText(REMOVE_FAILED)
    expect(refresh).toHaveTextContent(NOT_REFRESHED)
    // Each in a line of its own, so neither is read out again when the other changes.
    expect(removal).not.toBe(refresh)
    expect(removal).toHaveAttribute('role', 'alert')

    await user.click(button('Retry links'))
    await waitFor(() => {
      expect(screen.queryByText(NOT_REFRESHED)).toBeNull()
    })
    expect(screen.getByText(REMOVE_FAILED)).toBe(removal)
  })

  it('stops saying it cannot tell of a removal once a reading shows the job has gone', async () => {
    const user = userEvent.setup()
    const other = linkWith({ id: 3, external_id: '3003' })
    service({ get: [listed(linkWith(), other), broken, listed(other)], delete: [broken] })
    render(<LinksPanel />)
    await screen.findByRole('list')
    await user.click(button(`Remove ${NUMBERED}`))
    expect(await screen.findByText(REMOVE_UNSURE)).toBeVisible()

    fireEvent(document, new Event('visibilitychange'))

    await waitFor(() => {
      expect(screen.queryByRole('heading', { name: NUMBERED })).toBeNull()
    })
    expect(screen.queryByText(REMOVE_UNSURE)).toBeNull()
  })

  it('goes on with an add that had no answer once the list holds its job', async () => {
    const user = userEvent.setup()
    const other = linkWith({ id: 3, external_id: '3003' })
    service({ get: [listed(other), listed(linkWith(), other)], post: [broken] })
    render(<LinksPanel />)
    await screen.findByRole('list')

    await add(user)

    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent('Job added')
    })
    expect(screen.getByRole('heading', { name: NUMBERED })).toBeVisible()
    expect(addressInput()).toHaveValue('')
    for (const alert of screen.getAllByRole('alert')) {
      expect(alert).toBeEmptyDOMElement()
    }
  })

  const LEVER_JOB = '0b1c2d3e-4f50-4617-8293-a4b5c6d7e8f9'
  it.each([
    ['a Greenhouse one', ` ${ADDRESS.toUpperCase()}#apply `, linkWith()],
    [
      'a Lever one',
      `https://jobs.lever.co/Fennimarsh/${LEVER_JOB}/apply?lever-source=example`,
      linkWith({ source: 'lever', board: 'Fennimarsh', external_id: LEVER_JOB }),
    ],
    [
      'an Ashby one',
      `https://jobs.ashbyhq.com/Fennimarsh/${LEVER_JOB.toUpperCase()}/application`,
      linkWith({ source: 'ashby', board: 'fennimarsh', external_id: LEVER_JOB }),
    ],
  ])('finds the job of an address after an add that had no answer: %s', async (_name, typed, link) => {
    const user = userEvent.setup()
    const newer = linkWith({ id: 9, external_id: '9009' })
    service({ get: [listed(), listed(newer, link)], post: [broken] })
    render(<LinksPanel />)

    await add(user, typed)

    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent('Job added')
    })
    expect(addressInput()).toHaveValue('')
  })

  it.each([
    ['a job of another number', linkWith({ external_id: '3003' })],
    ['a job of that number on another board', linkWith({ board: 'fennimarsh' })],
  ])('does not take %s for the one typed, and keeps what was typed', async (_name, other) => {
    const user = userEvent.setup()
    service({ get: [listed(), listed(other)], post: [broken] })
    render(<LinksPanel />)

    await add(user)

    expect(await screen.findByText(ADD_UNSURE)).toBeVisible()
    expect(addressInput()).toHaveValue(ADDRESS)
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
  })

  it('says that a job was in the list already when its add had no answer', async () => {
    const user = userEvent.setup()
    service({ get: [listed(linkWith())], post: [broken] })
    render(<LinksPanel />)
    await screen.findByRole('list')

    await add(user)

    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent('That job is already in your links')
    })
    expect(addressInput()).toHaveValue('')
  })

  it('finds the job after an add that had no answer with no list shown before', async () => {
    const user = userEvent.setup()
    service({ get: [broken, listed(linkWith())], post: [broken] })
    render(<LinksPanel />)
    await screen.findByText(NOT_LOADED)

    await add(user)

    expect(await screen.findByRole('heading', { name: NUMBERED })).toBeVisible()
    expect(addressInput()).toHaveValue('')
  })

  it('says that a job could not be added when its add was never sent', async () => {
    const user = userEvent.setup()
    const fetchMock = service({ get: [listed()] })
    render(<LinksPanel />)
    await screen.findByText('No jobs added yet.')
    clerk.getToken.mockRejectedValue(new Error('offline'))

    await add(user)

    expect(await screen.findByText(ADD_FAILED)).toBeVisible()
    expect(callsWith(fetchMock, 'POST')).toHaveLength(0)
  })

  it('goes on with a removal that had no answer once the list lacks its job', async () => {
    const user = userEvent.setup()
    service({ get: [listed(linkWith()), listed()], delete: [broken] })
    render(<LinksPanel />)
    await screen.findByRole('list')

    await user.click(button(`Remove ${NUMBERED}`))

    expect(await screen.findByText('No jobs added yet.')).toBeVisible()
    expect(screen.getByRole('status')).toHaveTextContent('Job removed')
    for (const alert of screen.getAllByRole('alert')) {
      expect(alert).toBeEmptyDOMElement()
    }
    expect(screen.getByRole('heading', { level: 2 })).toHaveFocus()
  })

  it('cannot tell whether a job was added when the read fails too, and keeps what was typed', async () => {
    const user = userEvent.setup()
    const fetchMock = service({ get: [listed(), broken], post: [broken] })
    render(<LinksPanel />)
    await waitFor(() => {
      expect(screen.getByRole('status')).toBeEmptyDOMElement()
    })

    await add(user)

    expect(await screen.findByText(ADD_UNSURE)).toBeVisible()
    expect(callsWith(fetchMock, 'GET')).toHaveLength(2)
    expect(addressInput()).toHaveValue(ADDRESS)
  })

  it.each([
    ['refused', () => linksAnswer(422, { detail: REFUSAL, reason: 'not-a-job-address' }), REFUSAL],
    ['not answered', broken, ADD_UNSURE],
  ])('leaves focus where the person has moved it when an add is %s', async (_name, reply, sentence) => {
    const user = userEvent.setup()
    const post = heldReply()
    service({ get: [listed()], post: [post.reply] })
    render(
      <>
        <LinksPanel />
        <input aria-label="Words" />
      </>,
    )
    await add(user)
    const words = screen.getByRole('textbox', { name: 'Words' })
    await user.type(words, 'mark')

    await post.give(reply())

    expect(screen.getByText(sentence)).toBeVisible()
    expect(words).toHaveFocus()
    await user.keyboard('eting')
    expect(words).toHaveValue('marketing')
    expect(addressInput()).toHaveValue(ADDRESS)
  })

  it('names each Remove button by its place too, which may be all that differs', async () => {
    service({
      get: [
        listed(
          openLink({ location: 'New York' }),
          { ...openLink({ location: 'London' }), id: 3 },
          { ...openLink({ location: null }), id: 4 },
        ),
      ],
    })

    render(<LinksPanel />)

    await screen.findByRole('list')
    const names = screen
      .getAllByRole('button', { name: /^Remove / })
      .map((one) => one.getAttribute('aria-label'))
    expect(names).toEqual([
      'Remove Harbour Engineer, Ottermere Example, New York',
      'Remove Harbour Engineer, Ottermere Example, London',
      'Remove Harbour Engineer, Ottermere Example',
    ])
  })

  it('offers Retry when the list does not load, and still takes an address', async () => {
    const user = userEvent.setup()
    service({ get: [broken, listed(linkWith())] })
    render(<LinksPanel />)
    expect(await screen.findByText(NOT_LOADED)).toBeVisible()
    expect(button('Add')).toHaveAttribute('aria-disabled', 'false')

    await user.click(button('Retry links'))

    expect(await screen.findByRole('heading', { name: NUMBERED })).toBeVisible()
    expect(screen.queryByText(NOT_LOADED)).toBeNull()
    expect(screen.queryByRole('button', { name: 'Retry links' })).toBeNull()
    expect(screen.getByRole('heading', { level: 2 })).toHaveFocus()
  })

  it('reads again as the page comes back into view, and keeps the list when that fails', async () => {
    service({ get: [listed(linkWith()), listed(openLink()), broken] })
    render(<LinksPanel />)
    expect(await screen.findByRole('heading', { name: NUMBERED })).toBeVisible()

    fireEvent(document, new Event('visibilitychange'))
    expect(await screen.findByText('Harbour Engineer')).toBeVisible()

    fireEvent(document, new Event('visibilitychange'))
    expect(await screen.findByText(NOT_REFRESHED)).toBeVisible()
    expect(screen.getByText('Harbour Engineer')).toBeVisible()
  })

  it('moves focus to the heading when a read takes away the link whose button held it', async () => {
    service({ get: [listed(linkWith()), listed({ ...openLink(), id: 99 })] })
    render(<LinksPanel />)
    await screen.findByRole('list')
    button(`Remove ${NUMBERED}`).focus()

    fireEvent(document, new Event('visibilitychange'))

    expect(await screen.findByText('Harbour Engineer')).toBeVisible()
    expect(screen.getByRole('heading', { level: 2 })).toHaveFocus()
  })

  it('reads the list once on mount, and again each time the page changes', async () => {
    const fetchMock = service({
      get: [listed(openLink()), listed(openLink({ marked: 'applied' }))],
    })
    const { rerender } = render(<LinksPanel changes={0} />)
    expect(await screen.findByText('Harbour Engineer')).toBeVisible()
    expect(callsWith(fetchMock, 'GET')).toHaveLength(1)

    rerender(<LinksPanel changes={1} />)

    expect(await screen.findByText('You applied to this job.')).toBeVisible()
    expect(callsWith(fetchMock, 'GET')).toHaveLength(2)
  })

  it.each(['GET', 'POST', 'DELETE'])('gives up a %s still out when it goes', async (method) => {
    const user = userEvent.setup()
    const fetchMock = service(method === 'GET' ? {} : { get: [listed(openLink())] })
    const { unmount } = render(<LinksPanel />)
    if (method === 'POST') {
      await screen.findByRole('listitem')
      await add(user)
    } else if (method === 'DELETE') {
      await user.click(await screen.findByRole('button', { name: /^Remove/ }))
    }
    await waitFor(() => {
      expect(callsWith(fetchMock, method)).toHaveLength(1)
    })
    const signal = callsWith(fetchMock, method)[0][1]?.signal
    expect(signal?.aborted).toBe(false)

    unmount()

    expect(signal?.aborted).toBe(true)
  })
})
