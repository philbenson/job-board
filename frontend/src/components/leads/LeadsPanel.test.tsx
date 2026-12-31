import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { LeadsBody, ListedLead } from '../../api/leads.ts'
import type { Mark } from '../../api/marks.ts'
import { RELOAD } from '../../api/request.ts'
import { leadsBody } from '../../test/listedLeads.ts'
import {
  marksAnswer,
  markWith,
  NEWER,
  newerMark,
  NO_RATING,
  standingAnswer,
  undoneAnswer,
  undoRefused,
  updateWith,
} from '../../test/markAnswers.ts'
import { never } from '../../test/requests.ts'
import { LeadsPanel } from './LeadsPanel.tsx'

const clerk = vi.hoisted(() => ({
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken: clerk.getToken }),
}))

const SESSION_TOKEN = 'header.payload.signature'

const LOADING = 'Loading your leads…'
const NOT_LOADED = 'Could not load your leads.'
const CHANGED_SINCE =
  'Its job board says this posting was changed after it was rated. The rating was made from the earlier version.'
const NOT_REFRESHED = 'Could not refresh your leads.'
const NONE_TO_SHOW =
  'No leads to show. A job that you add under Jobs you added is listed at once. Others appear when scoring next runs, once your model key and a target title are saved. They must match your titles and places, unless you pasted their link. Scoring may wait until your profile has gone half an hour without a change. A lead leaves when you say you applied or pass. If no new leads appear, see whether the line on your saved model key, above, says that scoring stopped. If it does not, try a shorter or more common title.'
const PROFILE_AS_IT_WAS =
  'A lead is rated against your profile and its posting as they are when it is scored. A change to your profile applies to postings rated after it. A posting that is reworded later is not rated again. The posted pay is what the model read in the posting, so check it there.'
const BEFORE_RATED = 'A job that you added is listed before it is rated.'
const WITH_NO_RATING = 'A job with no rating counts as a 3 out of 5, or as the fit that you gave it.'
const WITH_A_NOTE =
  'The pay and the office days that you noted beside a job count where no rating gives them.'
const NEWER_FIRST =
  'Newer postings are rated first; older ones follow on later runs while there is room.'
const ORDERED_BY =
  'Starred leads come first. The order follows your weights, and the pay and places in your profile, as they were when this list last loaded.'
const NEWEST_COME_FIRST =
  'Starred leads come first. The order goes by the date each posting gives. Those that give none come last.'

const PLATFORM_LEAD = {
  posting_id: 7,
  title: 'Platform Lead',
  company: 'Example Co',
  location: 'Remote',
  url: 'https://boards.example.com/jobs/7',
  source: 'greenhouse',
  published_at: '2026-09-01T12:00:00Z',
  score: 5,
  reason: 'Right on target.',
  scored_at: '2026-09-02T12:00:00Z',
  own_fit: null,
  fit: 92,
  matches: ['Eight years of Go', 'Led a platform team'],
  gaps: ['No Kubernetes'],
  pay_ask: 210_000,
  posted_pay_low: 180_000,
  posted_pay_high: 220_000,
  workplace: 'hybrid',
  rank: 87,
  starred: false,
  quick_apply: false,
  has_brief: false,
  has_resume: false,
  changed_since_rated: false,
  still_weighing: null,
  noted: false,
  keeps_documents: false,
  closed_at: null,
} satisfies ListedLead

// Rated before the details were asked for, so it has none.
const STAFF_ENGINEER = {
  posting_id: 8,
  title: 'Staff Engineer',
  company: 'example-board',
  location: null,
  url: 'https://boards.example.com/jobs/8',
  source: 'ashby',
  published_at: null,
  score: 4,
  reason: 'A close match.',
  scored_at: '2026-09-03T12:00:00Z',
  own_fit: null,
  fit: null,
  matches: null,
  gaps: null,
  pay_ask: null,
  posted_pay_low: null,
  posted_pay_high: null,
  workplace: null,
  rank: 41,
  starred: false,
  quick_apply: null,
  has_brief: false,
  has_resume: false,
  changed_since_rated: false,
  still_weighing: null,
  noted: false,
  keeps_documents: false,
  closed_at: null,
} satisfies ListedLead

function answer(status: number, body: LeadsBody | { detail: string }): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    }),
  )
}

function leads(...shown: ListedLead[]): Promise<Response> {
  return answer(200, leadsBody(shown))
}

// A reply the test sends when it chooses.
function laterAnswer(): {
  reply: Promise<Response>
  send: (response: Promise<Response>) => void
} {
  let send: (response: Promise<Response>) => void = () => {}
  const reply = new Promise<Response>((resolve) => {
    send = resolve
  })
  return { reply, send }
}

// The leads route answers each request with the next reply in turn.
function service(...replies: Array<(init?: RequestInit) => Promise<Response>>) {
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    if (url !== '/api/leads/search') {
      return Promise.reject(new TypeError(`unexpected request to ${url}`))
    }
    const reply = replies.shift()
    return (reply ?? never)(init)
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function showPage(state: DocumentVisibilityState): void {
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue(state)
  act(() => {
    document.dispatchEvent(new Event('visibilitychange'))
  })
}

// Lets settled requests reach the component before the page is read.
async function settle(): Promise<void> {
  await act(() => new Promise((resolve) => setTimeout(resolve, 0)))
}

// The date as the person's own locale writes it.
function shownDate(iso: string): string {
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium' }).format(
    new Date(iso),
  )
}

async function shownLeads(): Promise<HTMLElement[]> {
  const list = await screen.findByRole('list', { name: 'Your leads, best first' })
  // The list's own items: a lead may hold lists of its matches and gaps.
  return within(list)
    .getAllByRole('listitem')
    .filter((item) => item.parentElement === list)
}

function linesOf(list: HTMLElement): (string | null)[] {
  return within(list)
    .getAllByRole('listitem')
    .map((item) => item.textContent)
}

function titlesShown(items: HTMLElement[]): string[] {
  return items.map((item) => within(item).getByRole('heading', { level: 3 }).textContent ?? '')
}

describe('LeadsPanel', () => {
  beforeEach(() => {
    clerk.getToken.mockReset()
    clerk.getToken.mockResolvedValue(SESSION_TOKEN)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('says it is loading, then lists the leads in the order the service gave', async () => {
    const fetchMock = service(() => leads(PLATFORM_LEAD, STAFF_ENGINEER))

    render(<LeadsPanel />)

    expect(screen.getByRole('heading', { level: 2, name: 'Your leads' })).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent(LOADING)
    expect(titlesShown(await shownLeads())).toEqual(['Platform Lead', 'Staff Engineer'])
    expect(screen.queryByText(LOADING)).not.toBeInTheDocument()
    expect(screen.queryByText(/^Showing the best/)).not.toBeInTheDocument()
    const init = fetchMock.mock.calls[0]?.[1]
    expect(new Headers(init?.headers).get('Authorization')).toBe(
      `Bearer ${SESSION_TOKEN}`,
    )
  })

  it('says of a lead whose posting changed after it was rated that the rating is from before, and only of that one', async () => {
    service(() => leads({ ...PLATFORM_LEAD, changed_since_rated: true }, STAFF_ENGINEER))

    render(<LeadsPanel />)

    const [changed, other] = await shownLeads()
    expect(changed).toHaveTextContent(CHANGED_SINCE)
    expect(other).not.toHaveTextContent(CHANGED_SINCE)
  })

  it('says why a lead is still being weighed, and offers the note and the documents of that one alone', async () => {
    service(() =>
      leads(
        { ...PLATFORM_LEAD, own_fit: 2, still_weighing: 'The commute.', noted: true, keeps_documents: true },
        STAFF_ENGINEER,
      ),
    )

    render(<LeadsPanel />)

    const [weighed, other] = await shownLeads()
    expect(weighed).toHaveTextContent('Your fit 2 out of 5')
    expect(weighed).toHaveTextContent('Still weighing: The commute.')
    expect(within(weighed).getByRole('button', { name: /^Show your note/ })).toBeVisible()
    expect(within(weighed).getByRole('button', { name: /^Show your documents/ })).toBeVisible()
    expect(within(other).queryByRole('button', { name: /your (note|documents)/ })).toBeNull()
  })

  it('says at each job that the person added that they did, rated or not, open or closed, in either list', async () => {
    const own = { ...PLATFORM_LEAD, source: 'own', url: '' }
    const shown = [
      STAFF_ENGINEER,
      own,
      { ...own, ...NO_RATING, posting_id: 9, title: 'Harbour Engineer' },
      { ...own, posting_id: 10, title: 'Lamp Engineer', closed_at: '2026-12-18T12:00:00Z' },
    ]
    service(
      () => leads(...shown),
      () => leads(...shown),
    )
    const user = userEvent.setup()
    render(<LeadsPanel />)
    const theirs = () =>
      screen
        .getAllByText('You added this job yourself.')
        .map((line) => within(line.closest('li')!).getByRole('heading').textContent)
    const added = ['Platform Lead', 'Harbour Engineer', 'Lamp Engineer']
    await shownLeads()
    expect(theirs()).toEqual(added)

    await user.click(screen.getByRole('checkbox', { name: 'Keep each company’s leads together' }))
    await user.click(screen.getByRole('button', { name: 'Find leads' }))

    await screen.findByRole('list', { name: 'Your leads by company, best first' })
    expect(theirs()).toEqual(added)
  })

  it('says of a job that the person added that they changed it, since no board did', async () => {
    service(() => leads({ ...PLATFORM_LEAD, source: 'own', url: '', changed_since_rated: true }))

    render(<LeadsPanel />)

    const [added] = await shownLeads()
    expect(added).toHaveTextContent(
      'You changed this job after it was rated. The rating was made from what it said before.',
    )
    expect(added).not.toHaveTextContent(/job board/)
    expect(within(added!).queryByRole('link', { name: PLATFORM_LEAD.title })).not.toBeInTheDocument()
  })

  describe('while the service works out a long list', () => {
    beforeEach(() => {
      vi.useFakeTimers()
    })

    afterEach(() => {
      vi.useRealTimers()
    })

    it('shows the leads that come after eight seconds', async () => {
      service(
        () =>
          new Promise((resolve) => {
            setTimeout(() => resolve(leads(PLATFORM_LEAD)), 8_000)
          }),
      )
      render(<LeadsPanel />)

      await act(() => vi.advanceTimersByTimeAsync(8_000))

      expect(screen.getByRole('link', { name: 'Platform Lead' })).toBeInTheDocument()
      expect(screen.queryByText(NOT_LOADED)).not.toBeInTheDocument()
    })

    it('says after 15 seconds without an answer that they could not be loaded', async () => {
      service(never)
      render(<LeadsPanel />)

      await act(() => vi.advanceTimersByTimeAsync(14_999))
      expect(screen.getByRole('status')).toHaveTextContent(LOADING)

      await act(() => vi.advanceTimersByTimeAsync(1))
      expect(screen.getByText(NOT_LOADED)).toBeInTheDocument()
    })
  })

  it('shows each lead as text: a link to the posting, the company and location, the score, the reason and the dates', async () => {
    service(() => leads(PLATFORM_LEAD))

    render(<LeadsPanel />)
    const [item] = await shownLeads()
    const lead = within(item as HTMLElement)

    const link = lead.getByRole('link', { name: 'Platform Lead' })
    expect(link).toHaveAttribute('href', 'https://boards.example.com/jobs/7')
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
    expect(lead.getByText('Example Co · Remote')).toBeInTheDocument()
    expect(lead.getByText('Score 5 out of 5')).toBeInTheDocument()
    expect(lead.getByText('Right on target.')).toBeInTheDocument()
    expect(
      lead.getByText(`Published ${shownDate(PLATFORM_LEAD.published_at)}`),
    ).toBeInTheDocument()
    expect(
      lead.getByText(`Rated ${shownDate(PLATFORM_LEAD.scored_at)}`),
    ).toBeInTheDocument()
  })

  it('leaves out the location and the publish date when the posting gives neither', async () => {
    service(() => leads(STAFF_ENGINEER))

    render(<LeadsPanel />)
    const [item] = await shownLeads()
    const lead = within(item as HTMLElement)

    expect(lead.getByText('example-board')).toBeInTheDocument()
    expect(lead.getByText('Score 4 out of 5')).toBeInTheDocument()
    expect(lead.queryByText(/Published/)).not.toBeInTheDocument()
    expect(
      lead.getByText(`Rated ${shownDate(STAFF_ENGINEER.scored_at)}`),
    ).toBeInTheDocument()
  })

  it('says in plain words that a job has no rating, with nothing left empty where one would be', async () => {
    service(() => leads({ ...PLATFORM_LEAD, ...NO_RATING }))

    render(<LeadsPanel />)
    const [item] = await shownLeads()
    const lead = within(item as HTMLElement)

    expect(lead.getByText('This job has no rating.')).toBeInTheDocument()
    expect(lead.getByText('Overall 87 out of 100')).toBeInTheDocument()
    expect(lead.getByText('Hybrid')).toBeInTheDocument()
    expect(lead.queryByText(/^(Score|Fit|Your fit|Rated)/)).not.toBeInTheDocument()
    expect((item as HTMLElement).querySelector('p:empty')).toBeNull()
  })

  it('says where a job with no rating stands, only while the list has one and its place rests on it', async () => {
    const unrated = { ...PLATFORM_LEAD, ...NO_RATING }
    service(
      () => leads(STAFF_ENGINEER),
      () => leads(STAFF_ENGINEER, unrated),
      () => leads(STAFF_ENGINEER, unrated),
    )
    const user = userEvent.setup()
    render(<LeadsPanel />)
    await shownLeads()
    expect(screen.getByText(PROFILE_AS_IT_WAS)).toBeInTheDocument()
    expect(screen.getByText(ORDERED_BY)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Find leads' }))
    await screen.findAllByText('This job has no rating.')

    expect(screen.getByText(`${PROFILE_AS_IT_WAS} ${BEFORE_RATED}`)).toBeInTheDocument()
    expect(screen.getByText(`${ORDERED_BY} ${WITH_NO_RATING}`)).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Order'), 'Newest first')
    await user.click(screen.getByRole('button', { name: 'Find leads' }))

    expect(await screen.findByText(NEWEST_COME_FIRST)).toBeInTheDocument()
    expect(screen.getByText(`${PROFILE_AS_IT_WAS} ${BEFORE_RATED}`)).toBeInTheDocument()
  })

  it('says that what the person noted counts in the order, only while a job on the list has a note and the order reads it', async () => {
    service(
      () => leads(PLATFORM_LEAD, { ...STAFF_ENGINEER, noted: true }),
      () => leads(PLATFORM_LEAD, { ...STAFF_ENGINEER, noted: true }),
    )
    const user = userEvent.setup()
    render(<LeadsPanel />)
    await shownLeads()
    expect(screen.getByText(`${ORDERED_BY} ${WITH_A_NOTE}`)).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Order'), 'Newest first')
    await user.click(screen.getByRole('button', { name: 'Find leads' }))

    expect(await screen.findByText(NEWEST_COME_FIRST)).toBeInTheDocument()
  })

  it('shows the fit the person gave a job as theirs, whether it has a rating or not', async () => {
    service(() =>
      leads(
        { ...PLATFORM_LEAD, ...NO_RATING, own_fit: 4 },
        { ...STAFF_ENGINEER, own_fit: 2 },
      ),
    )

    render(<LeadsPanel />)
    const [unrated, rated] = (await shownLeads()).map((item) => within(item))

    expect(unrated?.getByText('Your fit 4 out of 5')).toBeInTheDocument()
    expect(unrated?.getByText('This job has no rating.')).toBeInTheDocument()
    expect(rated?.getByText('Your fit 2 out of 5')).toBeInTheDocument()
    expect(rated?.getByText('Score 4 out of 5')).toBeInTheDocument()
  })

  it('shows the fit, the rank as an overall number, the workplace, the posted pay and what to ask for', async () => {
    service(() => leads(PLATFORM_LEAD))

    render(<LeadsPanel />)
    const [item] = await shownLeads()
    const lead = within(item as HTMLElement)

    expect(lead.getByText('Fit 92 out of 100')).toBeInTheDocument()
    expect(lead.getByText('Overall 87 out of 100')).toBeInTheDocument()
    expect(lead.getByText('Hybrid')).toBeInTheDocument()
    expect(lead.getByText('Posted pay $180,000 to $220,000 a year')).toBeInTheDocument()
    expect(lead.getByText('Ask for $210,000 a year')).toBeInTheDocument()
  })

  it.each([
    ['one figure given as both ends', 180_000, 180_000, 'Posted pay $180,000 a year'],
    ['only the lowest', 180_000, null, 'Posted pay from $180,000 a year'],
    ['only the highest', null, 220_000, 'Posted pay up to $220,000 a year'],
  ])('says the posted pay plainly for %s', async (_case, low, high, words) => {
    service(() =>
      leads({ ...PLATFORM_LEAD, posted_pay_low: low, posted_pay_high: high }),
    )

    render(<LeadsPanel />)
    const [item] = await shownLeads()

    expect(within(item as HTMLElement).getByText(words)).toBeInTheDocument()
  })

  it('lists the matches and the gaps apart, each list under its own name', async () => {
    service(() => leads(PLATFORM_LEAD))

    render(<LeadsPanel />)
    const [item] = await shownLeads()
    const lead = within(item as HTMLElement)

    expect(linesOf(lead.getByRole('list', { name: 'Matches' }))).toEqual([
      'Eight years of Go',
      'Led a platform team',
    ])
    expect(linesOf(lead.getByRole('list', { name: 'Gaps' }))).toEqual(['No Kubernetes'])
    // The names are on the page too, not only in the accessibility tree.
    expect(lead.getByText('Matches')).toBeInTheDocument()
    expect(lead.getByText('Gaps')).toBeInTheDocument()
  })

  it('leaves out a list with nothing in it, and its name', async () => {
    service(() => leads({ ...PLATFORM_LEAD, gaps: [] }))

    render(<LeadsPanel />)
    const [item] = await shownLeads()
    const lead = within(item as HTMLElement)

    expect(lead.getByRole('list', { name: 'Matches' })).toBeInTheDocument()
    expect(lead.queryByRole('list', { name: 'Gaps' })).not.toBeInTheDocument()
    expect(lead.queryByText('Gaps')).not.toBeInTheDocument()
  })

  it('has a button for each kind of writing that the list says a job has', async () => {
    const kinds = Object.keys(PLATFORM_LEAD).filter((field) => field.startsWith('has_'))
    const allWritten = Object.fromEntries(kinds.map((kind) => [kind, true]))
    service(() => leads({ ...PLATFORM_LEAD, ...allWritten }))

    render(<LeadsPanel />)
    const [item] = await shownLeads()

    expect(
      within(item as HTMLElement)
        .getAllByRole('button', { name: /^Show the / })
        .map((button) => button.textContent),
      `a button is needed for each of ${kinds.join(', ')}: its panel, its part of useLeadWritings.ts and its place in LeadWritings.tsx, all in src/components/writings/`,
    ).toHaveLength(kinds.length)
  })

  it('shows a lead rated before the details were asked for whole, with no empty line', async () => {
    service(() => leads(STAFF_ENGINEER))

    render(<LeadsPanel />)
    const [item] = await shownLeads()
    const lead = item as HTMLElement

    expect([...lead.children].map((line) => line.textContent)).toEqual([
      'Staff Engineer',
      'example-board',
      'Score 4 out of 5 · Overall 41 out of 100',
      'A close match.',
      `Rated ${shownDate(STAFF_ENGINEER.scored_at)}`,
      'It is not known how long the application form is.',
      'Write a note',
      'Add a document',
      'I applied Pass ☆ Star',
      'Write a brief',
      'Tailor my resume',
    ])
    expect(within(lead).queryByRole('list')).not.toBeInTheDocument()
  })

  it.each([
    [
      'tags a lead that is quick to apply to, and tells a screen reader why',
      true,
      'Quick apply, at most one short written answer',
    ],
    ['says when the form is unknown', null, 'It is not known how long the application form is.'],
    ['says nothing of a form that asks for more', false, undefined],
  ])('%s', async (_case, quick, words) => {
    service(() => leads({ ...PLATFORM_LEAD, quick_apply: quick }))

    render(<LeadsPanel />)
    const [item] = await shownLeads()

    const lines = [...(item as HTMLElement).children].map((line) => line.textContent)
    expect(lines.filter((line) => /\b(apply|form)\b/i.test(line))).toEqual(
      words === undefined ? [] : [words],
    )
  })

  it('credits Jobicy, with a link to the job there, and names no other source', async () => {
    service(() => leads({ ...PLATFORM_LEAD, source: 'jobicy' }, STAFF_ENGINEER))

    render(<LeadsPanel />)
    const [fromJobicy, fromABoard] = await shownLeads()

    expect(fromJobicy).toHaveTextContent('From Jobicy')
    expect(
      within(fromJobicy as HTMLElement).getByRole('link', { name: 'Jobicy' }),
    ).toHaveAttribute('href', PLATFORM_LEAD.url)
    expect(fromABoard).not.toHaveTextContent('From')
  })

  it('credits Jobicy without a link when the address is not one to follow', async () => {
    service(() => leads({ ...PLATFORM_LEAD, source: 'jobicy', url: 'javascript:alert(1)' }))

    render(<LeadsPanel />)
    const [item] = await shownLeads()

    expect(item).toHaveTextContent('From Jobicy')
    expect(within(item as HTMLElement).queryByRole('link')).not.toBeInTheDocument()
  })

  it('shows markup from a posting and its rating as text, never as HTML', async () => {
    const markup = '<img src=x onerror=alert(1)>'
    service(() =>
      leads({
        ...PLATFORM_LEAD,
        title: `Title ${markup}`,
        company: `Company ${markup}`,
        location: `Location ${markup}`,
        reason: `Reason ${markup}`,
        matches: [`Match ${markup}`],
        gaps: [`Gap ${markup}`],
      }),
    )

    render(<LeadsPanel />)
    const [item] = await shownLeads()
    const lead = within(item as HTMLElement)

    expect((item as HTMLElement).querySelector('img')).toBeNull()
    expect(lead.getByRole('link', { name: `Title ${markup}` })).toBeInTheDocument()
    expect(lead.getByText(`Company ${markup} · Location ${markup}`)).toBeInTheDocument()
    expect(lead.getByText(`Reason ${markup}`)).toBeInTheDocument()
    expect(lead.getByText(`Match ${markup}`)).toBeInTheDocument()
    expect(lead.getByText(`Gap ${markup}`)).toBeInTheDocument()
  })

  it.each([
    ['a script address', 'javascript:alert(1)'],
    ['a data address', 'data:text/html,<p>hello</p>'],
    ['an address that does not parse', 'boards.example.com/jobs/7'],
  ])('shows the title as plain text, not a link, for %s', async (_case, url) => {
    service(() => leads({ ...PLATFORM_LEAD, url }))

    render(<LeadsPanel />)
    const [item] = await shownLeads()
    const lead = within(item as HTMLElement)

    expect(lead.getByRole('heading', { level: 3 })).toHaveTextContent('Platform Lead')
    expect(lead.queryByRole('link')).not.toBeInTheDocument()
  })

  it('says how leads are rated only when there are leads', async () => {
    service(() => leads(PLATFORM_LEAD))

    render(<LeadsPanel />)
    await shownLeads()

    expect(screen.getByText(PROFILE_AS_IT_WAS)).toBeInTheDocument()
    expect(screen.getByText(NEWER_FIRST)).toBeInTheDocument()
    expect(screen.getByText(ORDERED_BY)).toBeInTheDocument()
  })

  it('says there are no leads, when they come and go, and nothing about how they are rated', async () => {
    service(() => leads())

    render(<LeadsPanel />)

    const said = await screen.findByText(/^No leads to show/)
    expect(said.textContent).toBe(NONE_TO_SHOW)
    expect(within(said).getByRole('link', { name: 'Jobs you added' })).toHaveAttribute(
      'href',
      '#jobs-you-added',
    )
    expect(screen.queryByRole('list')).not.toBeInTheDocument()
    expect(screen.queryByText(PROFILE_AS_IT_WAS)).not.toBeInTheDocument()
    expect(screen.queryByText(NEWER_FIRST)).not.toBeInTheDocument()
    expect(screen.queryByText(ORDERED_BY)).not.toBeInTheDocument()
  })

  it('says how many of all the leads it shows', async () => {
    service(() =>
      answer(200, leadsBody([PLATFORM_LEAD, STAFF_ENGINEER], { total: 1400 })),
    )

    render(<LeadsPanel />)
    await shownLeads()

    expect(screen.getByText('Showing 2 of 1,400.')).toBeInTheDocument()
  })

  it('says it could not load the leads, asks again on Retry, and moves focus to the heading once it loads', async () => {
    const user = userEvent.setup()
    const retried = laterAnswer()
    service(
      () => answer(503, { detail: 'down' }),
      () => retried.reply,
    )

    render(<LeadsPanel />)

    expect(await screen.findByRole('alert')).toHaveTextContent(NOT_LOADED)
    await user.click(screen.getByRole('button', { name: 'Retry leads' }))
    expect(screen.getByRole('status')).toHaveTextContent(LOADING)
    expect(screen.queryByText(NOT_LOADED)).not.toBeInTheDocument()
    retried.send(leads(PLATFORM_LEAD))
    expect(titlesShown(await shownLeads())).toEqual(['Platform Lead'])
    // Retry has left the page; focus goes to the heading, not to the page.
    expect(document.activeElement).toBe(
      screen.getByRole('heading', { level: 2, name: 'Your leads' }),
    )
  })

  it('keeps Retry on the page and focused while a retry reads, held, and through a second failure', async () => {
    const user = userEvent.setup()
    const retried = laterAnswer()
    const fetchMock = service(
      () => answer(503, { detail: 'down' }),
      () => retried.reply,
    )

    render(<LeadsPanel />)
    expect(await screen.findByRole('alert')).toHaveTextContent(NOT_LOADED)
    const retry = screen.getByRole('button', { name: 'Retry leads' })
    await user.click(retry)
    await settle()

    expect(screen.getByRole('button', { name: 'Retry leads' })).toBe(retry)
    expect(retry).toHaveFocus()
    expect(retry).toHaveAttribute('aria-disabled', 'true')
    expect(screen.getByRole('status')).toHaveTextContent(LOADING)
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    await user.click(retry)
    await settle()
    expect(fetchMock).toHaveBeenCalledTimes(2)

    retried.send(answer(503, { detail: 'down' }))
    await settle()
    expect(screen.getByRole('alert')).toHaveTextContent(NOT_LOADED)
    expect(screen.getByRole('button', { name: 'Retry leads' })).toBe(retry)
    expect(retry).toHaveFocus()
    expect(retry).toHaveAttribute('aria-disabled', 'false')
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
  })

  it('keeps one status line and one alert line on the page, empty while the list is shown', async () => {
    service(() => leads(PLATFORM_LEAD))

    render(<LeadsPanel />)
    const status = screen.getByRole('status')
    const alert = screen.getByRole('alert')
    expect(status).toHaveTextContent(LOADING)
    expect(alert).toBeEmptyDOMElement()
    await shownLeads()

    expect(screen.getByRole('status')).toBe(status)
    expect(screen.getByRole('alert')).toBe(alert)
    expect(status).toBeEmptyDOMElement()
    expect(alert).toBeEmptyDOMElement()
  })

  it('keeps the list shown when a refresh fails, says so under the heading, asks again on Retry, and moves focus to the heading once it loads', async () => {
    const user = userEvent.setup()
    service(
      () => leads(PLATFORM_LEAD),
      () => answer(503, { detail: 'down' }),
      () => leads(STAFF_ENGINEER),
    )

    render(<LeadsPanel />)
    await shownLeads()
    showPage('visible')
    await settle()

    const list = screen.getByRole('list', { name: 'Your leads, best first' })
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent(NOT_REFRESHED)
    expect(titlesShown(await shownLeads())).toEqual(['Platform Lead'])
    expect(
      screen
        .getByRole('heading', { level: 2, name: 'Your leads' })
        .compareDocumentPosition(alert) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
    expect(alert.compareDocumentPosition(list) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    await user.click(screen.getByRole('button', { name: 'Retry leads' }))
    await settle()

    expect(titlesShown(await shownLeads())).toEqual(['Staff Engineer'])
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    expect(screen.queryByRole('button', { name: 'Retry leads' })).not.toBeInTheDocument()
    expect(document.activeElement).toBe(
      screen.getByRole('heading', { level: 2, name: 'Your leads' }),
    )
  })

  it('moves focus to the heading when a refresh loads while Retry holds focus, unpressed', async () => {
    service(
      () => answer(503, { detail: 'down' }),
      () => leads(PLATFORM_LEAD),
    )

    render(<LeadsPanel />)
    expect(await screen.findByRole('alert')).toHaveTextContent(NOT_LOADED)
    act(() => {
      screen.getByRole('button', { name: 'Retry leads' }).focus()
    })
    showPage('visible')
    await settle()

    expect(titlesShown(await shownLeads())).toEqual(['Platform Lead'])
    expect(screen.queryByRole('button', { name: 'Retry leads' })).not.toBeInTheDocument()
    expect(document.activeElement).toBe(
      screen.getByRole('heading', { level: 2, name: 'Your leads' }),
    )
  })

  it('leaves focus where it is when Retry leaves the page without holding it', async () => {
    service(
      () => answer(503, { detail: 'down' }),
      () => leads(PLATFORM_LEAD),
    )

    render(
      <>
        <button type="button">Elsewhere</button>
        <LeadsPanel />
      </>,
    )
    expect(await screen.findByRole('alert')).toHaveTextContent(NOT_LOADED)
    const elsewhere = screen.getByRole('button', { name: 'Elsewhere' })
    act(() => {
      elsewhere.focus()
    })
    showPage('visible')
    await settle()

    expect(titlesShown(await shownLeads())).toEqual(['Platform Lead'])
    expect(screen.queryByRole('button', { name: 'Retry leads' })).not.toBeInTheDocument()
    expect(elsewhere).toHaveFocus()
  })

  it('keeps the list shown while it asks again as the page comes back into view, then shows the new one, leaving focus alone', async () => {
    const refreshed = laterAnswer()
    const fetchMock = service(
      () => leads(PLATFORM_LEAD),
      () => refreshed.reply,
    )

    render(<LeadsPanel />)
    expect(titlesShown(await shownLeads())).toEqual(['Platform Lead'])
    showPage('hidden')
    await settle()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    showPage('visible')
    await settle()

    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(titlesShown(await shownLeads())).toEqual(['Platform Lead'])
    expect(screen.queryByText(LOADING)).not.toBeInTheDocument()
    refreshed.send(leads(STAFF_ENGINEER))
    await settle()
    expect(titlesShown(await shownLeads())).toEqual(['Staff Engineer'])
    expect(screen.getByRole('heading', { level: 2, name: 'Your leads' })).not.toHaveFocus()
  })

  it('reads the list again each time the weights are saved, keeping the old list and quiet meanwhile', async () => {
    const later = laterAnswer()
    const fetchMock = service(() => leads(PLATFORM_LEAD, STAFF_ENGINEER), () => later.reply)
    const { rerender } = render(<LeadsPanel changes={0} />)
    expect(await shownLeads()).toHaveLength(2)

    rerender(<LeadsPanel changes={1} />)
    await settle()

    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(await shownLeads()).toHaveLength(2)
    expect(screen.getByRole('status')).toBeEmptyDOMElement()

    later.send(leads(STAFF_ENGINEER))
    await settle()

    expect(await shownLeads()).toHaveLength(1)
    rerender(<LeadsPanel changes={1} />)
    await settle()
    expect(fetchMock).toHaveBeenCalledTimes(2)
  })

  it('never shows an answer asked for before the weights were saved over one asked for after', async () => {
    const before = laterAnswer()
    service(() => before.reply, () => leads(STAFF_ENGINEER))
    const { rerender } = render(<LeadsPanel changes={0} />)
    await settle()
    rerender(<LeadsPanel changes={1} />)
    expect(await shownLeads()).toHaveLength(1)

    before.send(leads(PLATFORM_LEAD, STAFF_ENGINEER))
    await settle()

    expect(await shownLeads()).toHaveLength(1)
  })

  it('cancels a request still out when the page comes into view again, and shows only the newest answer', async () => {
    const stale = laterAnswer()
    const newest = laterAnswer()
    const fetchMock = service(
      () => leads(PLATFORM_LEAD),
      () => stale.reply,
      () => newest.reply,
    )

    render(<LeadsPanel />)
    await shownLeads()
    showPage('visible')
    await settle()
    showPage('visible')
    await settle()

    // The cancelled request is no failure: the list stays, with nothing said.
    expect(fetchMock.mock.calls[1]?.[1]?.signal?.aborted).toBe(true)
    expect(titlesShown(await shownLeads())).toEqual(['Platform Lead'])
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    expect(screen.queryByRole('button', { name: 'Retry leads' })).not.toBeInTheDocument()
    stale.send(leads(PLATFORM_LEAD))
    newest.send(leads(STAFF_ENGINEER))
    await settle()

    expect(titlesShown(await shownLeads())).toEqual(['Staff Engineer'])
  })

  it('cancels the request still out when it leaves the page', async () => {
    const fetchMock = service()

    const { unmount } = render(<LeadsPanel />)
    await settle()
    expect(fetchMock).toHaveBeenCalledTimes(1)
    unmount()

    expect(fetchMock.mock.calls[0]?.[1]?.signal?.aborted).toBe(true)
  })
})

describe('marking a lead', () => {
  const REASON_NOT_SAVED =
  'You already passed on this job, and the reason you just typed was not saved.'
const SIGN_IN_AGAIN = 'The service did not accept your sign-in. Sign in again.'
const NO_LONGER_A_LEAD = 'That was not saved: this job is no longer among your leads.'
const WHY = { name: 'Why pass? (optional)' }
  const ON_PLATFORM = 'Platform Lead, Example Co, Remote'
  const APPLIED = 'You applied to this job. It leaves this list when the list next loads.'
  const PASSED = 'You passed on this job. It leaves this list when the list next loads.'
  const ALREADY = 'You already passed on this job. Undo that first to mark it as applied.'

  /** Leads that load, and the marks routes answering each request with the next of `replies`. */
  function marksService(...replies: Array<() => Promise<Response>>) {
    const asked: { method: string; url: string; body: unknown }[] = []
    const lists: Array<() => Promise<Response>> = []
    vi.stubGlobal('fetch', (url: string, init?: RequestInit) => {
      if (url === '/api/leads/search') {
        return (lists.shift() ?? (() => leads(PLATFORM_LEAD, STAFF_ENGINEER)))()
      }
      const { method = 'GET', body } = init ?? {}
      asked.push({ method, url, body: body === undefined ? null : JSON.parse(String(body)) })
      return (replies.shift() ?? never)()
    })
    return { asked, lists }
  }

  const marked = (fields: Partial<Mark> = {}) =>
    marksAnswer(200, markWith({ lead: PLATFORM_LEAD, ...fields }))

  // The address of an undo of the mark on a posting, which says when that was made.
  const undoUrl = (postingId: number, markedAt = markWith().marked_at) =>
    `/api/marks/${postingId}?marked_at=${encodeURIComponent(markedAt)}`

  const button = (name: string) => screen.getByRole('button', { name })
  const titleOf = (name: string) => screen.getByRole('heading', { level: 3, name })

  beforeEach(() => {
    clerk.getToken.mockReset()
    clerk.getToken.mockResolvedValue(SESSION_TOKEN)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('marks a lead as applied to, leaves it in its place with focus on what says so, and tells the page', async () => {
    const user = userEvent.setup()
    const onMarked = vi.fn()
    const { asked } = marksService(() => marked())
    render(<LeadsPanel onMarked={onMarked} />)
    await shownLeads()

    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()

    expect(asked).toEqual([{ method: 'PUT', url: '/api/marks/7', body: { kind: 'applied' } }])
    const items = await shownLeads()
    expect(titlesShown(items)).toEqual(['Platform Lead', 'Staff Engineer'])
    expect(items[0]).toHaveTextContent(APPLIED)
    expect(items[1]).not.toHaveTextContent(APPLIED)
    expect(screen.getByRole('status')).toHaveTextContent('Saved')
    expect(screen.getByText(APPLIED)).toHaveFocus()
    expect(onMarked).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['pressed twice', '{Enter}', '{Enter}'],
    ['held down', '{Enter>}', '{Enter>6/}'],
  ])('keeps the mark it made, and takes back no other, when Enter is %s', async (_how, first, then) => {
    const user = userEvent.setup()
    const { asked } = marksService(() => marked(), undoneAnswer)
    render(<LeadsPanel />)
    await shownLeads()
    const sent = () => asked.map(({ method }) => method)
    button(`I applied to ${ON_PLATFORM}`).focus()

    await user.keyboard(first)
    await settle()
    await user.keyboard(then)
    await settle()
    expect(sent()).toEqual(['PUT'])

    button(`Undo applying to ${ON_PLATFORM}`).focus()
    await user.keyboard(first)
    await settle()
    await user.keyboard(then)
    await settle()
    expect(sent()).toEqual(['PUT', 'DELETE'])
  })

  it('does not pass while the Enter that opened its form is still held down', async () => {
    const user = userEvent.setup()
    const { asked } = marksService(() => marked({ kind: 'passed' }))
    render(<LeadsPanel />)
    await shownLeads()
    button(`Pass on ${ON_PLATFORM}`).focus()

    await user.keyboard('{Enter>6/}')
    expect(screen.getByRole('textbox', WHY)).toHaveFocus()
    expect(asked).toEqual([])

    await user.keyboard('{Enter}')
    expect(asked).toHaveLength(1)
  })

  it('asks why before passing, says who reads it, and sends the reason', async () => {
    const user = userEvent.setup()
    const { asked } = marksService(() => marked({ kind: 'passed', reason: 'Too junior.' }))
    render(<LeadsPanel />)
    await shownLeads()

    await user.click(button(`Pass on ${ON_PLATFORM}`))
    const why = screen.getByRole('textbox', WHY)
    expect(why).toHaveFocus()
    expect(why).toHaveAccessibleDescription(
      'It changes no score. The interviewer reads your latest reasons when your next interview starts, and a question about your leads can read them too. The web addresses in them that begin with https:// or www. are left out.',
    )
    expect(asked).toEqual([])
    await user.type(why, '  Too junior. {Enter}')
    await settle()

    expect(asked).toEqual([
      { method: 'PUT', url: '/api/marks/7', body: { kind: 'passed', reason: 'Too junior.' } },
    ])
    expect((await shownLeads())[0]).toHaveTextContent(PASSED)
    expect(screen.getByText(PASSED)).toHaveFocus()
  })

  it('passes with no reason', async () => {
    const user = userEvent.setup()
    const { asked } = marksService(() => marked({ kind: 'passed' }))
    render(<LeadsPanel />)
    await shownLeads()

    await user.click(button(`Pass on ${ON_PLATFORM}`))
    await user.click(button(`Pass on ${ON_PLATFORM}`))
    await settle()

    expect(asked[0]?.body).toEqual({ kind: 'passed', reason: null })
  })

  it('passes on nothing when that is cancelled, with focus back on Pass and the reason kept', async () => {
    const user = userEvent.setup()
    const { asked } = marksService()
    render(<LeadsPanel />)
    await shownLeads()
    await user.click(button(`Pass on ${ON_PLATFORM}`))
    await user.type(screen.getByRole('textbox', WHY), 'Too jun')

    await user.click(button(`Cancel passing on ${ON_PLATFORM}`))

    expect(screen.queryByRole('textbox', WHY)).not.toBeInTheDocument()
    expect(button(`Pass on ${ON_PLATFORM}`)).toHaveFocus()
    expect(asked).toEqual([])
    await user.click(button(`Pass on ${ON_PLATFORM}`))
    expect(screen.getByRole('textbox', WHY)).toHaveValue('Too jun')
  })

  it('takes a mark back by the posting the service marked, which may be another board\'s', async () => {
    const user = userEvent.setup()
    const onMarked = vi.fn()
    const { asked } = marksService(() => marked({ posting_id: 31 }), undoneAnswer)
    render(<LeadsPanel onMarked={onMarked} />)
    await shownLeads()
    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()

    await user.click(button(`Undo applying to ${ON_PLATFORM}`))
    await settle()

    expect(asked[1]).toEqual({ method: 'DELETE', url: undoUrl(31), body: null })
    expect(screen.queryByText(APPLIED)).not.toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('Undone')
    expect(titleOf('Platform Lead')).toHaveFocus()
    expect(onMarked).toHaveBeenCalledTimes(2)
  })

  it('holds the buttons while a change runs, and sends it once', async () => {
    const user = userEvent.setup()
    const later = laterAnswer()
    const { asked } = marksService(() => later.reply)
    render(<LeadsPanel />)
    await shownLeads()

    await user.click(button(`I applied to ${ON_PLATFORM}`))

    expect(screen.getByRole('status')).toHaveTextContent('Saving…')
    for (const name of [`I applied to ${ON_PLATFORM}`, 'Pass on Staff Engineer, example-board']) {
      expect(button(name)).toHaveAttribute('aria-disabled', 'true')
      await user.click(button(name))
    }
    expect(screen.queryByRole('textbox', WHY)).not.toBeInTheDocument()
    later.send(marked())
    await settle()
    expect(asked).toHaveLength(1)
    expect(button('Pass on Staff Engineer, example-board')).toHaveAttribute(
      'aria-disabled',
      'false',
    )
  })

  it('leaves focus where the person has gone meanwhile', async () => {
    const user = userEvent.setup()
    const later = laterAnswer()
    marksService(() => later.reply)
    render(<LeadsPanel />)
    await shownLeads()
    await user.click(button(`I applied to ${ON_PLATFORM}`))
    screen.getByRole('link', { name: 'Staff Engineer' }).focus()

    later.send(marked())
    await settle()

    expect(screen.getByText(APPLIED)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Staff Engineer' })).toHaveFocus()
  })

  it('says beside the lead that a change failed, keeps what was typed, and lets it be tried again', async () => {
    const user = userEvent.setup()
    const onMarked = vi.fn()
    const down = () => marksAnswer(500, { detail: 'down' })
    const passed = markWith({ lead: PLATFORM_LEAD, kind: 'passed', reason: 'Too junior.' })
    const { asked } = marksService(
      down,
      () => standingAnswer(),
      () => marksAnswer(200, passed),
      down,
      () => standingAnswer({ mark: passed }),
      undoneAnswer,
    )
    render(<LeadsPanel onMarked={onMarked} />)
    await shownLeads()
    await user.click(button(`Pass on ${ON_PLATFORM}`))
    await user.type(screen.getByRole('textbox', WHY), 'Too junior.{Enter}')
    await settle()

    const [first] = await shownLeads()
    expect(first).toHaveTextContent('That is not saved yet. Try again.')
    expect(screen.getAllByText(/not saved yet/)).toHaveLength(1)
    expect(asked[1]).toEqual({ method: 'GET', url: '/api/leads/7/standing', body: null })
    expect(screen.getByRole('textbox', WHY)).toHaveValue('Too junior.')
    // Nobody has said that anything is wrong with the reason.
    expect(screen.getByRole('textbox', WHY)).toBeValid()
    expect(screen.getByRole('textbox', WHY)).toHaveAccessibleDescription(/^That is not saved yet/)
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
    // It may be made yet, and the page then has it among the marks.
    expect(onMarked).toHaveBeenCalledTimes(1)

    await user.click(button(`Pass on ${ON_PLATFORM}`))
    await settle()
    expect(screen.queryByText(/not saved yet/)).not.toBeInTheDocument()
    await user.click(button(`Undo passing on ${ON_PLATFORM}`))
    await settle()
    expect(screen.getByText('That is not undone yet. Try again.')).toBeInTheDocument()
    expect(screen.getByText(PASSED)).toBeInTheDocument()

    await user.click(button(`Undo passing on ${ON_PLATFORM}`))
    await settle()
    expect(screen.queryByText(PASSED)).not.toBeInTheDocument()
    await user.click(button(`Pass on ${ON_PLATFORM}`))
    expect(screen.getByRole('textbox', WHY)).toHaveValue('')
  })

  it('shows a mark and an undo that were made though their answers were lost, as any other', async () => {
    const user = userEvent.setup()
    const onMarked = vi.fn()
    const lost = () => Promise.reject(new TypeError('the answer was lost'))
    const standing = laterAnswer()
    const { asked } = marksService(
      lost,
      () => standing.reply,
      lost,
      () => standingAnswer(),
    )
    render(<LeadsPanel onMarked={onMarked} />)
    await shownLeads()

    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()
    // Nothing is said, and nothing else can be sent, until it is known.
    expect(asked).toHaveLength(2)
    expect(screen.getByRole('status')).toHaveTextContent('Saving…')
    expect(button('I applied to Staff Engineer, example-board')).toHaveAttribute(
      'aria-disabled',
      'true',
    )
    standing.send(standingAnswer({ mark: markWith({ lead: PLATFORM_LEAD }) }))
    await settle()
    expect(screen.getByText(APPLIED)).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('Saved')
    expect(screen.getByText(APPLIED)).toHaveFocus()
    expect(onMarked).toHaveBeenCalledTimes(1)

    await user.click(button(`Undo applying to ${ON_PLATFORM}`))
    await settle()
    expect(screen.queryByText(APPLIED)).not.toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('Undone')
    expect(titleOf('Platform Lead')).toHaveFocus()
    expect(onMarked).toHaveBeenCalledTimes(2)
  })

  it('shows the other mark the job has by then, says so beside the lead, and has the page read the marks', async () => {
    const user = userEvent.setup()
    const onMarked = vi.fn()
    marksService(
      () => marksAnswer(500, { detail: 'down' }),
      () => standingAnswer({ mark: markWith({ lead: PLATFORM_LEAD, kind: 'passed' }) }),
    )
    render(<LeadsPanel onMarked={onMarked} />)
    await shownLeads()

    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()

    const [first] = await shownLeads()
    expect(first).toHaveTextContent(PASSED)
    expect(first).toHaveTextContent('That was not saved: you already passed on this job.')
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
    expect(screen.getByText(PASSED)).toHaveFocus()
    expect(onMarked).toHaveBeenCalledTimes(1)
  })

  it('takes a pass that stands for the one it sent when it holds the reason as the service keeps it', async () => {
    const user = userEvent.setup()
    const reason = 'Zoë’s old team.'
    marksService(
      () => marksAnswer(500, { detail: 'down' }),
      () => standingAnswer({ mark: markWith({ lead: PLATFORM_LEAD, kind: 'passed', reason }) }),
    )
    render(<LeadsPanel />)
    await shownLeads()

    await user.click(button(`Pass on ${ON_PLATFORM}`))
    // The e and its two dots typed as two characters, which the service joins.
    await user.type(screen.getByRole('textbox', WHY), ' Zoe\u0308’s old team. ')
    await user.click(button(`Pass on ${ON_PLATFORM}`))
    await settle()

    expect((await shownLeads())[0]).toHaveTextContent(PASSED)
    expect(screen.getByRole('status')).toHaveTextContent('Saved')
    expect(screen.queryByText(REASON_NOT_SAVED)).not.toBeInTheDocument()
  })

  it.each([
    ['a pass with no reason', 'passed', null, 'Too far', PASSED, REASON_NOT_SAVED],
    ['a pass with another reason', 'passed', 'Too junior.', 'Too far', PASSED, REASON_NOT_SAVED],
    ['a pass without what cannot be seen', 'passed', 'Too far', 'Too far\u200b', PASSED, REASON_NOT_SAVED],
    [
      'an application',
      'applied',
      null,
      'Too far',
      APPLIED,
      'That was not saved: you already marked this job as applied.',
    ],
  ] as const)('shows %s that stands in place of the pass sent, and keeps the reason typed', async (_, kind, reason, typed, marked, said) => {
    const user = userEvent.setup()
    const onMarked = vi.fn()
    marksService(
      () => marksAnswer(500, { detail: 'down' }),
      () => standingAnswer({ mark: markWith({ lead: PLATFORM_LEAD, kind, reason }) }),
      undoneAnswer,
    )
    render(<LeadsPanel onMarked={onMarked} />)
    await shownLeads()

    await user.click(button(`Pass on ${ON_PLATFORM}`))
    await user.type(screen.getByRole('textbox', WHY), typed)
    await user.click(button(`Pass on ${ON_PLATFORM}`))
    await settle()

    const [first] = await shownLeads()
    expect(first).toHaveTextContent(marked)
    expect(first).toHaveTextContent(said)
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
    expect(screen.queryByRole('textbox', WHY)).not.toBeInTheDocument()
    const undo = screen.getByRole('button', { name: /^Undo/ })
    expect(screen.getByText(marked)).toHaveFocus()
    expect(onMarked).toHaveBeenCalledTimes(1)

    await user.click(undo)
    await settle()
    await user.click(button(`Pass on ${ON_PLATFORM}`))
    expect(screen.getByRole('textbox', WHY)).toHaveValue(typed)
  })

  it.each([
    ['made again as the other kind', { kind: 'passed', marked_at: '2026-12-20T12:00:00Z' }, PASSED, 'passed on it'],
    ["made on another board's posting", { kind: 'applied', posting_id: 31 }, APPLIED, 'applied to it'],
  ] as const)('shows the mark a job has that is not the one undone, %s, and never calls it undone', async (_, other, shown, how) => {
    const user = userEvent.setup()
    const onMarked = vi.fn()
    const mark = markWith({ lead: PLATFORM_LEAD, ...other })
    const { asked } = marksService(
      () => marked(),
      () => marksAnswer(500, { detail: 'down' }),
      () => standingAnswer({ mark }),
      undoneAnswer,
    )
    render(<LeadsPanel onMarked={onMarked} />)
    await shownLeads()
    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()

    await user.click(button(`Undo applying to ${ON_PLATFORM}`))
    await settle()

    const [first] = await shownLeads()
    expect(first).toHaveTextContent(shown)
    expect(first).toHaveTextContent(`This job has another mark now: you ${how}.`)
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
    const undo = screen.getByRole('button', { name: /^Undo/ })
    expect(undo).toHaveFocus()
    expect(onMarked).toHaveBeenCalledTimes(2)

    await user.click(undo)
    await settle()
    expect(asked.at(-1)).toMatchObject({ method: 'DELETE', url: undoUrl(mark.posting_id, mark.marked_at) })
    expect(screen.getByRole('status')).toHaveTextContent('Undone')
  })

  it('shows the newer mark in place of the one an undo named, and says why nothing was undone', async () => {
    const user = userEvent.setup()
    const onMarked = vi.fn()
    const newer = { kind: 'passed', marked_at: '2026-12-20T12:00:00Z' } as const
    const { asked } = marksService(
      () => marked(),
      () => newerMark('passed'),
      () => standingAnswer({ mark: markWith({ lead: PLATFORM_LEAD, ...newer }) }),
      undoneAnswer,
    )
    render(<LeadsPanel onMarked={onMarked} />)
    await shownLeads()
    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()

    await user.click(button(`Undo applying to ${ON_PLATFORM}`))
    await settle()

    const [first] = await shownLeads()
    expect(first).toHaveTextContent(PASSED)
    expect(first).not.toHaveTextContent(APPLIED)
    expect(first).toHaveTextContent(NEWER.passed)
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
    const undo = button(`Undo passing on ${ON_PLATFORM}`)
    expect(undo).toHaveFocus()
    expect(onMarked).toHaveBeenCalledTimes(2)

    await user.click(undo)
    await settle()
    expect(asked.at(-1)).toMatchObject({ method: 'DELETE', url: undoUrl(7, newer.marked_at) })
    expect(screen.getByRole('status')).toHaveTextContent('Undone')
  })

  it('is undone when the newer mark an undo met has gone too', async () => {
    const user = userEvent.setup()
    marksService(
      () => marked(),
      () => newerMark('passed'),
      () => standingAnswer(),
    )
    render(<LeadsPanel />)
    await shownLeads()
    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()

    await user.click(button(`Undo applying to ${ON_PLATFORM}`))
    await settle()

    expect(screen.getByRole('status')).toHaveTextContent('Undone')
    expect(titleOf('Platform Lead')).toHaveFocus()
  })

  it.each([
    ['a mark', 401, 'sign-in required', SIGN_IN_AGAIN, () => button(`I applied to ${ON_PLATFORM}`)],
    ['a mark', 404, 'no such lead', NO_LONGER_A_LEAD, () => button(`I applied to ${ON_PLATFORM}`)],
    ['a star', 401, 'sign-in required', SIGN_IN_AGAIN, () => button(`Star ${ON_PLATFORM}`)],
    ['a star', 404, 'no such lead', NO_LONGER_A_LEAD, () => button(`Star ${ON_PLATFORM}`)],
  ])('says why %s was refused with a %i, asks nothing after, and does not say to press again', async (_, status, detail, said, pressed) => {
    const user = userEvent.setup()
    const { asked } = marksService(() => marksAnswer(status, { detail }))
    render(<LeadsPanel />)
    await shownLeads()

    await user.click(pressed())
    await settle()

    const [first] = await shownLeads()
    expect(first).toHaveTextContent(said)
    expect(first).not.toHaveTextContent('Try again')
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
    expect(pressed()).toHaveFocus()
    expect(asked).toHaveLength(1)
  })

  it.each<[number, unknown, string, string]>([
    [422, [{ msg: 'use plain text only', loc: ['body', 'reason'] }], 'use plain text only.', 'true'],
    [404, 'no such lead', NO_LONGER_A_LEAD, 'false'],
    [409, 'You already applied to this job.', 'You already applied to this job.', 'false'],
    [401, 'sign-in required', SIGN_IN_AGAIN, 'false'],
  ])('says why a pass got a %i beside its reason, which is called wrong only when that is why', async (status, detail, said, wrong) => {
    const user = userEvent.setup()
    marksService(() => Promise.resolve(Response.json({ detail }, { status })))
    render(<LeadsPanel />)
    await shownLeads()

    await user.click(button(`Pass on ${ON_PLATFORM}`))
    await user.type(screen.getByRole('textbox', WHY), 'Too junior.{Enter}')
    await settle()

    const reason = screen.getByRole('textbox', WHY)
    expect(reason).toHaveAccessibleDescription(expect.stringContaining(said))
    expect(reason).toHaveAttribute('aria-invalid', wrong)
  })

  it('keeps a mark whose undo was refused as the session had ended, and says to sign in again', async () => {
    const user = userEvent.setup()
    const { asked } = marksService(
      () => marked(),
      () => marksAnswer(401, { detail: 'sign-in required' }),
    )
    render(<LeadsPanel />)
    await shownLeads()
    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()

    await user.click(button(`Undo applying to ${ON_PLATFORM}`))
    await settle()

    const [first] = await shownLeads()
    expect(first).toHaveTextContent(APPLIED)
    expect(first).toHaveTextContent(SIGN_IN_AGAIN)
    expect(asked).toHaveLength(2)
  })

  it('gives the change five seconds to answer, and then how the lead stands as long again', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true })
    try {
      const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })
      const { asked } = marksService()
      render(<LeadsPanel />)
      await shownLeads()
      await user.click(button(`I applied to ${ON_PLATFORM}`))
      expect(asked).toHaveLength(1)

      await act(() => vi.advanceTimersByTimeAsync(5_000))
      expect(asked).toHaveLength(2)
      expect(screen.getByRole('status')).toHaveTextContent('Saving…')

      await act(() => vi.advanceTimersByTimeAsync(5_000))
      expect(asked).toHaveLength(2)
      const [first] = await shownLeads()
      expect(first).toHaveTextContent(
        'We could not tell whether that was saved. Try again: it is safe to press twice.',
      )
      expect(button(`I applied to ${ON_PLATFORM}`)).toHaveAttribute('aria-disabled', 'false')
    } finally {
      vi.useRealTimers()
    }
  })

  it('says to sign in, and asks nothing of the service, when the session gave no token to send it with', async () => {
    const user = userEvent.setup()
    const { asked } = marksService()
    render(<LeadsPanel />)
    await shownLeads()
    clerk.getToken.mockResolvedValueOnce(null)

    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()

    expect(screen.getByText(SIGN_IN_AGAIN)).toBeInTheDocument()
    expect(asked).toEqual([])
  })

  it('asks for the page to be loaded again when it cannot read how a lead stands after a lost mark', async () => {
    const user = userEvent.setup()
    marksService(
      () => marksAnswer(500, { detail: 'down' }),
      () => Promise.resolve(Response.json({ mark: 'archived', starred: false })),
    )
    render(<LeadsPanel />)
    await shownLeads()

    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()

    expect(screen.getByText(RELOAD)).toBeInTheDocument()
    expect(button(`I applied to ${ON_PLATFORM}`)).toHaveAttribute('aria-disabled', 'false')
  })

  it('keeps a mark whose undo failed and has updates by then, as when the undo is refused', async () => {
    const user = userEvent.setup()
    const onMarked = vi.fn()
    marksService(
      () => marked(),
      () => marksAnswer(500, { detail: 'down' }),
      () => standingAnswer({ mark: markWith({ lead: PLATFORM_LEAD, updates: [updateWith()] }) }),
    )
    render(<LeadsPanel onMarked={onMarked} />)
    await shownLeads()
    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()

    await user.click(button(`Undo applying to ${ON_PLATFORM}`))
    await settle()

    const [first] = await shownLeads()
    expect(first).toHaveTextContent('This application has 1 update, which would go with it.')
    expect(first).toHaveTextContent(APPLIED)
    expect(onMarked).toHaveBeenCalledTimes(2)
  })

  it('lands nothing when the panel goes while it reads how the lead stands', async () => {
    const user = userEvent.setup()
    const onMarked = vi.fn()
    const standing = laterAnswer()
    const { asked } = marksService(
      () => marksAnswer(500, { detail: 'down' }),
      () => standing.reply,
    )
    const { unmount } = render(<LeadsPanel onMarked={onMarked} />)
    await shownLeads()
    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()
    expect(asked).toHaveLength(2)

    unmount()
    standing.send(standingAnswer({ mark: markWith({ lead: PLATFORM_LEAD }) }))
    await settle()

    expect(onMarked).not.toHaveBeenCalled()
  })

  it('keeps a mark whose undo would lose updates, says so beside the lead, and has the page read the marks', async () => {
    const user = userEvent.setup()
    const onMarked = vi.fn()
    marksService(() => marked(), () => undoRefused(2))
    render(<LeadsPanel onMarked={onMarked} />)
    await shownLeads()
    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()
    expect(onMarked).toHaveBeenCalledTimes(1)

    await user.click(button(`Undo applying to ${ON_PLATFORM}`))
    await settle()

    const [first] = await shownLeads()
    expect(first).toHaveTextContent('This application has 2 updates.')
    expect(first).toHaveTextContent('You applied to this job.')
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
    expect(button(`Undo applying to ${ON_PLATFORM}`)).toHaveFocus()
    expect(onMarked).toHaveBeenCalledTimes(2)
  })

  it('names the job whose undo was refused after it left the list, until another change', async () => {
    const user = userEvent.setup()
    const later = laterAnswer()
    const { lists } = marksService(() => marked(), () => later.reply)
    render(<LeadsPanel />)
    await shownLeads()
    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()
    lists.push(() => leads(STAFF_ENGINEER), () => leads(STAFF_ENGINEER))
    await user.click(button(`Undo applying to ${ON_PLATFORM}`))
    showPage('visible')
    await settle()

    later.send(undoRefused(2))
    await settle()
    // The person may have been in another tab when the answer came.
    showPage('visible')
    await settle()

    expect(await shownLeads()).toHaveLength(1)
    expect(screen.getByRole('alert')).toHaveTextContent(
      /^Platform Lead, Example Co, Remote: This application has 2 updates\./,
    )

    await user.click(button('I applied to Staff Engineer, example-board'))
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
  })

  it('shows the other mark the service says the job has, with its Undo, and has the page read the marks', async () => {
    const user = userEvent.setup()
    const onMarked = vi.fn()
    const { asked } = marksService(
      () => marksAnswer(409, { detail: ALREADY, marked: 'passed' }),
      () => standingAnswer({ mark: markWith({ lead: PLATFORM_LEAD, kind: 'passed' }) }),
    )
    render(<LeadsPanel onMarked={onMarked} />)
    await shownLeads()

    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()

    expect(asked[1]).toEqual({ method: 'GET', url: '/api/leads/7/standing', body: null })
    const [first] = await shownLeads()
    expect(first).toHaveTextContent(PASSED)
    expect(first).toHaveTextContent('That was not saved: you already passed on this job.')
    expect(button(`Undo passing on ${ON_PLATFORM}`)).toBeVisible()
    expect(screen.queryByText(APPLIED)).not.toBeInTheDocument()
    expect(onMarked).toHaveBeenCalledTimes(1)
  })

  it.each([
    ["the service's own words when the mark cannot be read", () => marksAnswer(500, { detail: 'down' }), ALREADY],
    [
      'to try again when it was taken back meanwhile',
      () => standingAnswer(),
      'That is not saved yet. Try again.',
    ],
  ])('says, of a job said to have another mark, %s', async (_what, read, says) => {
    const user = userEvent.setup()
    const onMarked = vi.fn()
    marksService(() => marksAnswer(409, { detail: ALREADY, marked: 'passed' }), read)
    render(<LeadsPanel onMarked={onMarked} />)
    await shownLeads()

    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()

    expect((await shownLeads())[0]).toHaveTextContent(says)
    expect(button(`I applied to ${ON_PLATFORM}`)).toBeVisible()
    expect(onMarked).toHaveBeenCalledTimes(1)
  })

  it('reads the list again after an undo when one read meanwhile left the lead out', async () => {
    const user = userEvent.setup()
    const later = laterAnswer()
    const { lists } = marksService(() => marked(), () => later.reply)
    render(<LeadsPanel />)
    await shownLeads()
    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()
    lists.push(() => leads(STAFF_ENGINEER))
    await user.click(button(`Undo applying to ${ON_PLATFORM}`))
    showPage('visible')
    await settle()
    expect(titlesShown(await shownLeads())).toEqual(['Staff Engineer'])

    later.send(undoneAnswer())
    await settle()

    expect(titlesShown(await shownLeads())).toEqual(['Platform Lead', 'Staff Engineer'])
    expect(screen.getByRole('status')).toHaveTextContent('Undone')
  })

  it('lets a marked lead go with the next list, its focus to the heading, and shows one undone elsewhere unmarked', async () => {
    const user = userEvent.setup()
    const { lists } = marksService(() => marked())
    const { rerender } = render(<LeadsPanel changes={0} />)
    await shownLeads()
    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()

    lists.push(() => leads(STAFF_ENGINEER))
    showPage('visible')
    await settle()
    expect(titlesShown(await shownLeads())).toEqual(['Staff Engineer'])
    expect(screen.getByRole('heading', { level: 2 })).toHaveFocus()

    rerender(<LeadsPanel changes={1} />)
    await settle()
    expect(titlesShown(await shownLeads())).toEqual(['Platform Lead', 'Staff Engineer'])
    expect(screen.queryByText(APPLIED)).not.toBeInTheDocument()
  })

  it('never shows a list asked for before a mark after it', async () => {
    const user = userEvent.setup()
    const before = laterAnswer()
    const { lists } = marksService(() => marked())
    render(<LeadsPanel />)
    await shownLeads()
    lists.push(() => before.reply, () => leads(STAFF_ENGINEER))
    showPage('visible')

    await user.click(button(`I applied to ${ON_PLATFORM}`))
    await settle()
    before.send(leads(PLATFORM_LEAD, STAFF_ENGINEER))
    await settle()

    expect(titlesShown(await shownLeads())).toEqual(['Staff Engineer'])
    expect(screen.getByRole('heading', { level: 2 })).toHaveFocus()
  })
})

describe('starring a lead', () => {
  const STAR_PLATFORM = 'Star Platform Lead, Example Co, Remote'
  const STAR_STAFF = 'Star Staff Engineer, example-board'
  const STARRED = { ...STAFF_ENGINEER, starred: true }

  /** Leads that load, the first not starred and the second starred, and each change answered with the next of `replies`. */
  function starsService(...replies: Array<() => Promise<Response>>) {
    const asked: string[] = []
    const lists: Array<() => Promise<Response>> = []
    vi.stubGlobal('fetch', (url: string, init?: RequestInit) => {
      if (url === '/api/leads/search') {
        return (lists.shift() ?? (() => leads(PLATFORM_LEAD, STARRED)))()
      }
      asked.push(`${init?.method ?? 'GET'} ${url}`)
      return (replies.shift() ?? never)()
    })
    return { asked, lists }
  }

  const done = () => Promise.resolve(new Response(null, { status: 204 }))
  const down = () => answer(500, { detail: 'down' })
  const star = (name: string) => screen.getByRole('button', { name })

  beforeEach(() => {
    clerk.getToken.mockReset()
    clerk.getToken.mockResolvedValue(SESSION_TOKEN)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  it('has a button beside the others that says whether the lead is starred, its star left out of its name', async () => {
    starsService()
    render(<LeadsPanel />)
    const [first, second] = await shownLeads()

    expect(star(STAR_PLATFORM)).toHaveAttribute('aria-pressed', 'false')
    expect(star(STAR_STAFF)).toHaveAttribute('aria-pressed', 'true')
    expect(first).toHaveTextContent('I applied Pass ☆ Star')
    expect(second).toHaveTextContent('I applied Pass ★ Star')
    expect(within(star(STAR_STAFF)).getByText('★')).toHaveAttribute('aria-hidden', 'true')
  })

  it('stars a lead and takes a star away, where it stands and with focus where it was', async () => {
    const user = userEvent.setup()
    const onMarked = vi.fn()
    const { asked } = starsService(done, done)
    render(<LeadsPanel onMarked={onMarked} />)
    await shownLeads()

    await user.click(star(STAR_PLATFORM))
    await settle()

    expect(asked).toEqual(['PUT /api/stars/7'])
    expect(star(STAR_PLATFORM)).toHaveAttribute('aria-pressed', 'true')
    expect(star(STAR_PLATFORM)).toHaveTextContent('★ Star')
    expect(star(STAR_PLATFORM)).toHaveFocus()
    expect(screen.getByRole('status')).toHaveTextContent(/^Starred$/)

    await user.click(star(STAR_STAFF))
    await settle()

    expect(asked[1]).toBe('DELETE /api/stars/8')
    expect(star(STAR_STAFF)).toHaveAttribute('aria-pressed', 'false')
    expect(star(STAR_STAFF)).toHaveFocus()
    expect(star(STAR_PLATFORM)).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('status')).toHaveTextContent(/^Star removed$/)
    expect(titlesShown(await shownLeads())).toEqual(['Platform Lead', 'Staff Engineer'])
    expect(onMarked).not.toHaveBeenCalled()
  })

  it('takes away a star given since the list was read', async () => {
    const user = userEvent.setup()
    const { asked } = starsService(done, done)
    render(<LeadsPanel />)
    await shownLeads()

    await user.click(star(STAR_PLATFORM))
    await settle()
    await user.click(star(STAR_PLATFORM))
    await settle()

    expect(asked).toEqual(['PUT /api/stars/7', 'DELETE /api/stars/7'])
    expect(star(STAR_PLATFORM)).toHaveAttribute('aria-pressed', 'false')
  })

  it('holds the buttons of every lead while a star is saved, and sends it once', async () => {
    const user = userEvent.setup()
    const later = laterAnswer()
    const { asked } = starsService(() => later.reply)
    render(<LeadsPanel />)
    await shownLeads()

    await user.click(star(STAR_PLATFORM))

    expect(screen.getByRole('status')).toHaveTextContent('Saving…')
    expect(star(STAR_PLATFORM)).toHaveAttribute('aria-pressed', 'false')
    for (const name of [
      STAR_PLATFORM,
      STAR_STAFF,
      'I applied to Platform Lead, Example Co, Remote',
      'Pass on Platform Lead, Example Co, Remote',
    ]) {
      expect(star(name)).toHaveAttribute('aria-disabled', 'true')
      await user.click(star(name))
    }
    later.send(done())
    await settle()
    expect(asked).toEqual(['PUT /api/stars/7'])
    expect(star(STAR_STAFF)).toHaveAttribute('aria-disabled', 'false')
  })

  it('says beside the lead that a star was not saved, shows it as it was, and lets it be tried again', async () => {
    const user = userEvent.setup()
    starsService(down, () => standingAnswer(), done)
    render(<LeadsPanel />)
    await shownLeads()

    await user.click(star(STAR_PLATFORM))
    await settle()

    const [first, second] = await shownLeads()
    expect(first).toHaveTextContent('That is not saved yet. Try again.')
    expect(second).not.toHaveTextContent('not saved yet')
    expect(star(STAR_PLATFORM)).toHaveAttribute('aria-pressed', 'false')
    expect(screen.getByRole('status')).toBeEmptyDOMElement()

    await user.click(star(STAR_PLATFORM))
    await settle()
    expect(screen.queryByText(/not saved yet/)).not.toBeInTheDocument()
    expect(star(STAR_PLATFORM)).toHaveAttribute('aria-pressed', 'true')
  })

  it.each([
    ['given', STAR_PLATFORM, true, 'Starred'],
    ['taken away', STAR_STAFF, false, 'Star removed'],
  ])('shows a star %s though its answer was lost', async (_, name, starred, said) => {
    const user = userEvent.setup()
    const { asked } = starsService(down, () => standingAnswer({ starred }))
    render(<LeadsPanel />)
    await shownLeads()

    await user.click(star(name))
    await settle()

    expect(asked[1]).toMatch(/^GET \/api\/leads\/[78]\/standing$/)
    expect(star(name)).toHaveAttribute('aria-pressed', String(starred))
    expect(screen.getByRole('status')).toHaveTextContent(said)
  })

  it('keeps the star given to a lead that is then marked and the mark undone', async () => {
    const user = userEvent.setup()
    starsService(done, () => marksAnswer(200, markWith({ lead: PLATFORM_LEAD })), undoneAnswer)
    render(<LeadsPanel />)
    await shownLeads()
    await user.click(star(STAR_PLATFORM))
    await settle()

    await user.click(star('I applied to Platform Lead, Example Co, Remote'))
    await settle()
    expect(screen.queryByRole('button', { name: STAR_PLATFORM })).not.toBeInTheDocument()
    await user.click(star('Undo applying to Platform Lead, Example Co, Remote'))
    await settle()

    expect(star(STAR_PLATFORM)).toHaveAttribute('aria-pressed', 'true')
  })

  it('goes by the next list, whatever was changed before it', async () => {
    const user = userEvent.setup()
    const { lists } = starsService(done)
    render(<LeadsPanel />)
    await shownLeads()
    await user.click(star(STAR_PLATFORM))
    await settle()

    lists.push(() => leads(STARRED, PLATFORM_LEAD))
    showPage('visible')
    await settle()

    expect(titlesShown(await shownLeads())).toEqual(['Staff Engineer', 'Platform Lead'])
    expect(star(STAR_PLATFORM)).toHaveAttribute('aria-pressed', 'false')
  })

  it('never shows a list asked for before a star after it', async () => {
    const user = userEvent.setup()
    const before = laterAnswer()
    const { lists } = starsService(done)
    render(<LeadsPanel />)
    await shownLeads()
    lists.push(
      () => before.reply,
      () => leads({ ...PLATFORM_LEAD, starred: true }, STARRED),
    )
    showPage('visible')

    await user.click(star(STAR_PLATFORM))
    await settle()
    before.send(leads(PLATFORM_LEAD, STARRED))
    await settle()

    expect(lists).toEqual([])
    expect(star(STAR_PLATFORM)).toHaveAttribute('aria-pressed', 'true')
  })
})
