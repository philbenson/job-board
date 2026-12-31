import { act, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { FilterWordsBody } from '../../api/filters.ts'
import type { FailureCode, InterviewBody } from '../../api/interview.ts'
import type { LeadsBody, ListedLead } from '../../api/leads.ts'
import type { LeadWeightsBody } from '../../api/leadWeights.ts'
import type { Mark } from '../../api/marks.ts'
import type { SavedModelKeyBody } from '../../api/modelKey.ts'
import type { ProfileBody } from '../../api/profile.ts'
import type { ResumeBody } from '../../api/resume.ts'
import type { ResumeTextBody } from '../../api/resumeText.ts'
import type { UsageBody } from '../../api/usage.ts'
import { briefAnswer, briefOfJobWith, writtenBriefWith } from '../../test/briefAnswers.ts'
import {
  callsTo,
  heldInterviewReply,
  interviewAnswer,
  interviewWith,
  stubInterviewService,
} from '../../test/interviewAnswers.ts'
import { linksAnswer, openLink } from '../../test/linkAnswers.ts'
import { leadsBody, listedLeadWith } from '../../test/listedLeads.ts'
import {
  marksAnswer,
  markWith,
  NEWER,
  newerMark,
  standingAnswer,
  undoneAnswer,
} from '../../test/markAnswers.ts'
import { ownJobsAnswer, ownJobWith } from '../../test/ownJobAnswers.ts'
import { profileWith } from '../../test/profileAnswers.ts'
import { GOOGLE, MODEL_PROVIDERS_URL, providersAnswer } from '../../test/providerAnswers.ts'
import {
  lastQuestionWith,
  questionsAnswer,
  questionsWith,
  runningQuestion,
} from '../../test/questionAnswers.ts'
import { never } from '../../test/requests.ts'
import { resumeAnswer, resumeOfJobWith, writtenResumeWith } from '../../test/resumeAnswers.ts'
import { Account } from './Account.tsx'

// A stand-in for Clerk, whose sign-in state each test sets.
const clerk = vi.hoisted(() => ({
  signedIn: false,
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({
  ClerkLoading: () => null,
  ClerkFailed: () => null,
  Show: (props: { when: string; children: ReactNode }) =>
    (props.when === 'signed-in') === clerk.signedIn ? props.children : null,
  SignInButton: (props: { children: ReactNode }) => props.children,
  UserButton: () => <button type="button" aria-label="Open user menu" />,
  useAuth: () => ({ isLoaded: true, isSignedIn: clerk.signedIn, getToken: clerk.getToken }),
}))

const NEEDS_KEY = 'Save a working key above first'
const NEEDS_TEXT = 'Check your resume’s text above first'
const UPLOADED_AT = '2026-11-07T20:29:59.747970Z'

const NOTHING_USED: UsageBody = {
  days: 30,
  lines: [],
  estimated_cents: null,
  some_costs_missing: false,
  priced_by: [],
  counted_since: null,
}
const ONE_QUESTION_USED: UsageBody = {
  ...NOTHING_USED,
  lines: [
    {
      purpose: 'questions',
      model: 'claude-opus-5-5',
      calls: 3,
      input_tokens: 9_000,
      cache_read_tokens: 0,
      cache_write_tokens: 0,
      output_tokens: 700,
      estimated_cents: 6,
    },
  ],
  estimated_cents: 6,
  counted_since: '2026-12-24',
}
const ONE_BRIEF_USED: UsageBody = {
  ...ONE_QUESTION_USED,
  lines: ONE_QUESTION_USED.lines.map((line) => ({ ...line, purpose: 'briefs', calls: 1 })),
}
const ONE_RESUME_USED: UsageBody = {
  ...ONE_QUESTION_USED,
  lines: ONE_QUESTION_USED.lines.map((line) => ({ ...line, purpose: 'resumes', calls: 1 })),
}
const ONE_TURN_USED: UsageBody = {
  ...NOTHING_USED,
  lines: [
    {
      purpose: 'interview',
      model: 'claude-opus-5-5',
      calls: 2,
      input_tokens: 5_000,
      cache_read_tokens: 0,
      cache_write_tokens: 0,
      output_tokens: 400,
      estimated_cents: 3,
    },
  ],
  estimated_cents: 3,
  counted_since: '2026-12-24',
}

function json(
  status: number,
  body:
    | SavedModelKeyBody
    | ResumeBody
    | ResumeTextBody
    | ProfileBody
    | LeadWeightsBody
    | LeadsBody
    | FilterWordsBody
    | UsageBody,
): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    }),
  )
}

function lead(postingId: number, title: string): ListedLead {
  return listedLeadWith({ posting_id: postingId, title })
}

// The interview's read names `first` as missing until the page has told it
// of a change, and nothing after; what is offered is always answered, and every
// other route answers as `others` says or never.
function stubPage(
  first: 'working-key' | 'checked-resume-text',
  others: Record<string, (init?: RequestInit) => Promise<Response>>,
) {
  let reads = 0
  return stubInterviewService(
    {
      read: () => {
        reads += 1
        return interviewAnswer(200, interviewWith({ missing: reads === 1 ? [first] : [] }))
      },
    },
    (url, init) => {
      if (url === MODEL_PROVIDERS_URL) {
        return providersAnswer()
      }
      const reply = others[`${init?.method ?? 'GET'} ${url}`]
      return (reply ?? never)(init)
    },
  )
}

/**
 * The full page, its interview running and so read every two seconds, on a
 * service that holds the deletion until `answer` gives its status.
 */
function stubDeletion() {
  let finish: (response: Response) => void = () => {}
  const page = stubFullPage('running')
  const service = vi.fn((url: string, init?: RequestInit) => {
    if (url === '/api/me' && init?.method === 'DELETE') {
      return new Promise<Response>((resolve) => {
        finish = resolve
      })
    }
    return page(url, init)
  })
  vi.stubGlobal('fetch', service)
  return Object.assign(service, {
    answer: async (status: 204 | 500) => {
      await act(async () => {
        finish(new Response(null, { status }))
        await vi.advanceTimersByTimeAsync(0)
      })
    },
  })
}

function asked(service: ReturnType<typeof stubDeletion>): string[] {
  return service.mock.calls.map(([url, init]) => `${init?.method ?? 'GET'} ${url}`)
}

function headings(): (string | null)[] {
  return screen.getAllByRole('heading', { level: 2 }).map((heading) => heading.textContent)
}

/** Time enough for any timer of the page, and the person back from another tab. */
async function comesBackLater() {
  await act(async () => {
    document.dispatchEvent(new Event('visibilitychange'))
    window.dispatchEvent(new Event('focus'))
    await vi.advanceTimersByTimeAsync(10_000)
  })
}

/** Every part of the page with something to show, so its buttons are all there. */
function stubFullPage(status: 'finished' | 'running' = 'finished') {
  const weights = { fit: 35, newness: 25, pay: 15, place: 15 }
  const text = 'Avery Example\nStaff Engineer, Example Widgets'
  return stubInterviewService(
    { read: () => interviewAnswer(200, interviewWith({ status })) },
    (url) => {
      switch (url) {
        case MODEL_PROVIDERS_URL:
          return providersAnswer()
        case '/api/model-key':
          return json(200, {
            provider: 'google',
            last_four: 'wxyz',
            checked_at: '2026-11-07T12:00:00Z',
            usable: true,
            failure: null,
            failed_at: null,
            scoring_stopped: null,
            scoring_stopped_at: null,
          })
        case '/api/resume':
          return json(200, { resume: { size_bytes: 52_000, uploaded_at: UPLOADED_AT } })
        case '/api/resume/text':
          return json(200, { uploaded_at: UPLOADED_AT, state: 'found', text, checked_at: null, corrected: false })
        case '/api/profile':
          return json(200, profileWith(['Designer']))
        case '/api/lead-weights':
          return json(200, { weights, defaults: weights })
        case '/api/leads/search':
          return json(200, leadsBody([lead(1, 'Platform Lead'), lead(2, 'Staff Engineer')]))
        case '/api/marks?kind=applied&offset=0':
          return marksAnswer(200, { marks: [markWith({ posting_id: 3 })], total: 101 })
        case '/api/marks?kind=passed&offset=0':
          return marksAnswer(200, {
            marks: [markWith({ kind: 'passed', lead: lead(4, 'Press Operator') })],
            total: 101,
          })
        case '/api/leads/1/brief':
        case '/api/leads/3/brief':
          return briefAnswer(200, briefOfJobWith())
        case '/api/leads/1/resume':
        case '/api/leads/3/resume':
          return resumeAnswer(200, resumeOfJobWith())
        case '/api/links':
          return linksAnswer(200, { links: [openLink()] })
        case '/api/own-jobs?offset=0':
          return ownJobsAnswer(200, { jobs: [ownJobWith()], total: 101 })
        case '/api/filters/words':
          return json(200, { words: ['sales'] })
        case '/api/usage':
          return json(200, NOTHING_USED)
        case '/api/questions/latest':
          return questionsAnswer(200, questionsWith({ last: lastQuestionWith() }))
        default:
          return never()
      }
    },
  )
}

describe('Account', () => {
  beforeEach(() => {
    clerk.getToken.mockReset()
    clerk.getToken.mockReturnValue(new Promise<string | null>(() => {}))
    vi.stubGlobal(
      'fetch',
      vi.fn(never),
    )
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('shows the profile and the leads beside the sign-in check when signed in', () => {
    clerk.signedIn = true

    render(<Account />)

    expect(
      screen.getByRole('heading', { level: 2, name: 'Your profile' }),
    ).toBeInTheDocument()
    expect(
      screen.getByRole('heading', { level: 2, name: 'Your leads' }),
    ).toBeInTheDocument()
    expect(
      screen.getByText('Confirming your sign-in with the service…'),
    ).toBeInTheDocument()
  })

  it('shows the model key, then what it was used for, then the resume, then the interview and the profile, then the weights, the leads, the box to ask about them, the jobs marked, the jobs added by link and by hand, what was filtered out and the way to delete it all when signed in', () => {
    clerk.signedIn = true

    render(<Account />)

    const headings = screen
      .getAllByRole('heading', { level: 2 })
      .map((heading) => heading.textContent)
    expect(headings).toEqual([
      'Model key',
      'What your key was used for',
      'Resume',
      'Interview',
      'Your profile',
      'How your leads are ranked',
      'Your leads',
      'Ask about your leads',
      'Jobs you applied to',
      'Jobs you passed on',
      'Add a job by its link',
      'Jobs you added',
      'Filtered out',
      'Delete my data',
    ])
  })

  it('has a link to the heading of every part, which can take focus, and from the end of each from the leads on a way back to the links', () => {
    clerk.signedIn = true
    render(<Account />)
    const parts = screen.getByRole('navigation', { name: 'On this page' })
    const target = (link: HTMLElement) =>
      document.getElementById((link.getAttribute('href') ?? '').replace(/^#/, ''))

    const links = within(parts).getAllByRole('link')
    expect(links.map((link) => link.textContent).toSorted()).toEqual(headings().toSorted())
    for (const link of links) {
      expect(target(link)?.tagName).toBe('H2')
      expect(target(link)).toHaveTextContent(link.textContent ?? '')
      expect(target(link)).toHaveAttribute('tabindex', '-1')
    }

    const back = screen.getAllByRole('link', { name: 'Back to the top' })
    expect(back).toHaveLength(7)
    for (const link of back) {
      expect(target(link)).toBe(parts)
    }
    expect(parts).toHaveAttribute('tabindex', '-1')
  })

  it('names the provider of the saved key wherever it says what is sent and who is paid', async () => {
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    const page = stubFullPage()
    vi.stubGlobal('fetch', (url: string, init?: RequestInit) =>
      url === '/api/interview'
        ? interviewAnswer(200, interviewWith({ missing: [] }))
        : page(url, init),
    )
    render(<Account />)

    const interview = screen.getByRole('region', { name: 'Interview' })
    expect(await within(interview).findByText(/It runs on your own Google key\./)).toBeVisible()
    expect(screen.getByRole('region', { name: 'Ask about your leads' })).toHaveTextContent(
      'It runs on your own Google key, which pays for it. Google is sent your question',
    )
    expect(screen.getByRole('region', { name: 'Delete my data' })).toHaveTextContent(
      'The key itself, at Google.',
    )
    for (const [list, job, sent] of [
      ['Your leads', /^Write a brief about Platform Lead/, /Google is sent the posting, your profile/],
      ['Your leads', /^Tailor my resume for Platform Lead/, /Google is sent the posting and the text/],
      ['Jobs you applied to', /^Write a brief about/, /Google is sent the posting, your profile/],
      ['Jobs you applied to', /^Tailor my resume for/, /Google is sent the posting and the text/],
    ] as const) {
      const jobs = screen.getByRole('region', { name: list })
      fireEvent.click(within(jobs).getByRole('button', { name: job }))
      expect(await within(jobs).findByText(sent)).toBeVisible()
    }
  })

  it('lays no failure on the provider of the key saved now, which may not be the one that failed', async () => {
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    const failed = { failure: 'no-credit' } as const
    const page = stubFullPage()
    vi.stubGlobal('fetch', (url: string, init?: RequestInit) => {
      switch (url) {
        case '/api/interview':
          return interviewAnswer(200, interviewWith({ status: 'failed', ...failed }))
        case '/api/questions/latest':
          return questionsAnswer(
            200,
            questionsWith({ last: lastQuestionWith({ answer: null, ...failed }) }),
          )
        case '/api/leads/1/brief':
          return briefAnswer(200, briefOfJobWith({ last_asked: 12, ...failed }))
        default:
          return page(url, init)
      }
    })
    render(<Account />)
    fireEvent.click(await screen.findByRole('button', { name: /^Write a brief about Platform Lead/ }))
    // The key saved now is Google's, and the page has heard so.
    expect(await screen.findByText(/Google is sent the posting/)).toBeVisible()

    const alerts = await screen.findAllByText(/is out of credit, or has reached/)
    expect(alerts).toHaveLength(3)
    for (const alert of alerts) {
      expect(alert).toHaveAttribute('role', 'alert')
      expect(alert).not.toHaveTextContent(/Anthropic|OpenAI|Google/)
    }
  })

  it('holds the interview and the profile in one area, the conversation first', () => {
    clerk.signedIn = true

    render(<Account />)

    const interview = screen.getByRole('region', { name: 'Interview' })
    const area = interview.parentElement
    expect(area).toHaveClass('interview-area')
    expect(area?.firstElementChild).toBe(interview)
    expect(area?.lastElementChild).toBe(screen.getByRole('region', { name: 'Your profile' }))
  })

  it('clears the line asking for a key once a key is saved, with no reload', async () => {
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    const user = userEvent.setup()
    const fetchMock = stubPage('working-key', {
      'GET /api/model-key': () =>
        Promise.resolve(new Response(JSON.stringify({ detail: 'no model key saved' }), { status: 404 })),
      'PUT /api/model-key': () =>
        json(200, {
          provider: 'anthropic',
          last_four: 'wxyz',
          checked_at: '2026-11-07T12:00:00Z',
          usable: true,
          failure: null,
          failed_at: null,
          scoring_stopped: null,
          scoring_stopped_at: null,
        }),
    })
    render(<Account />)
    const interview = screen.getByRole('region', { name: 'Interview' })
    expect(await within(interview).findByText(NEEDS_KEY)).toBeVisible()
    await user.type(await screen.findByLabelText('Anthropic API key'), 'sk-ant-api03-placeholder-wxyz')

    await user.click(within(screen.getByRole('region', { name: 'Model key' })).getByRole('button', { name: 'Save key' }))

    expect(await within(interview).findByRole('button', { name: 'Start the interview' })).toBeVisible()
    expect(within(interview).queryByText(NEEDS_KEY)).toBeNull()
    expect(callsTo(fetchMock, 'read')).toHaveLength(2)
  })

  it('clears the line asking for a checked resume text once the text is saved, with no reload', async () => {
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    const user = userEvent.setup()
    const text = 'Avery Example\nStaff Engineer, Example Widgets'
    const fetchMock = stubPage('checked-resume-text', {
      'GET /api/resume': () => json(200, { resume: { size_bytes: 52_000, uploaded_at: UPLOADED_AT } }),
      'GET /api/resume/text': () =>
        json(200, { uploaded_at: UPLOADED_AT, state: 'found', text, checked_at: null, corrected: false }),
      'PUT /api/resume/text': () =>
        json(200, { uploaded_at: UPLOADED_AT, state: 'found', text, checked_at: '2026-11-07T21:00:00Z', corrected: false }),
    })
    render(<Account />)
    const interview = screen.getByRole('region', { name: 'Interview' })
    expect(await within(interview).findByText(NEEDS_TEXT)).toBeVisible()
    const check = await screen.findByRole('region', { name: 'Resume text' })
    await within(check).findByLabelText('Your resume’s text')

    await user.click(within(check).getByRole('button', { name: 'Save text' }))

    expect(await within(interview).findByRole('button', { name: 'Start the interview' })).toBeVisible()
    expect(within(interview).queryByText(NEEDS_TEXT)).toBeNull()
    expect(callsTo(fetchMock, 'read')).toHaveLength(2)
  })

  it('reads the profile again once a read of the interview holds a new save, and shows it', async () => {
    vi.useFakeTimers()
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    const read = heldInterviewReply()
    let profileReads = 0
    stubInterviewService({ read: read.reply }, (url) => {
      if (url !== '/api/profile') {
        return never()
      }
      profileReads += 1
      return json(200, profileWith(profileReads === 1 ? ['Designer'] : ['Designer', 'Platform Engineer']))
    })
    render(<Account />)
    await act(() => vi.advanceTimersByTimeAsync(0))
    await act(() =>
      read.finish(200, interviewWith({ status: 'running', entries: [{ kind: 'person', text: 'Platform work' }] })),
    )
    const titles = within(screen.getByRole('region', { name: 'Target titles' }))
    expect(titles.getByText('Designer')).toBeVisible()
    expect(profileReads).toBe(1)

    await act(() => vi.advanceTimersByTimeAsync(2_000))
    await act(() =>
      read.finish(
        200,
        interviewWith({
          status: 'running',
          entries: [
            { kind: 'person', text: 'Platform work' },
            { kind: 'saved', section: 'target_titles' },
          ],
        }),
      ),
    )
    await act(() => vi.advanceTimersByTimeAsync(0))

    expect(titles.getByText('Platform Engineer')).toBeVisible()
    expect(profileReads).toBe(2)
  })

  it('reads what the key was used for again once a turn of the interview has ended, and shows it', async () => {
    vi.useFakeTimers()
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    const read = heldInterviewReply()
    let usageReads = 0
    stubInterviewService({ read: read.reply }, (url) => {
      if (url !== '/api/usage') {
        return never()
      }
      usageReads += 1
      return usageReads === 1 ? json(200, NOTHING_USED) : json(200, ONE_TURN_USED)
    })
    render(<Account />)
    await act(() => vi.advanceTimersByTimeAsync(0))
    await act(() => read.finish(200, interviewWith({ status: 'running' })))
    const used = within(screen.getByRole('region', { name: 'What your key was used for' }))
    expect(used.getByText('Nothing has been counted yet.')).toBeVisible()
    expect(usageReads).toBe(1)

    await act(() => vi.advanceTimersByTimeAsync(2_000))
    await act(() => read.finish(200, interviewWith({ status: 'waiting' })))
    await act(() => vi.advanceTimersByTimeAsync(0))

    expect(used.getByRole('listitem')).toHaveTextContent('Your interview')
    expect(usageReads).toBe(2)
  })

  it('reads what the key was used for again once a question has been answered, and shows it', async () => {
    vi.useFakeTimers()
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    let usageReads = 0
    let questionReads = 0
    stubPage('working-key', {
      'GET /api/usage': () => {
        usageReads += 1
        return json(200, usageReads === 1 ? NOTHING_USED : ONE_QUESTION_USED)
      },
      'GET /api/questions/latest': () => {
        questionReads += 1
        const last = questionReads === 1 ? runningQuestion() : lastQuestionWith()
        return questionsAnswer(200, questionsWith({ last }))
      },
    })
    render(<Account />)
    await act(() => vi.advanceTimersByTimeAsync(0))
    expect(usageReads).toBe(1)

    await act(() => vi.advanceTimersByTimeAsync(2_000))

    const used = within(screen.getByRole('region', { name: 'What your key was used for' }))
    expect(used.getByRole('listitem')).toHaveTextContent('Questions about your leads')
    expect(usageReads).toBe(2)
  })

  it.each(['Your leads', 'Jobs you applied to'])(
    'reads what the key was used for again once a brief asked for under "%s" has ended, and shows it',
    async (list) => {
      vi.useFakeTimers()
      clerk.signedIn = true
      clerk.getToken.mockResolvedValue('header.payload.signature')
      let usageReads = 0
      const running = briefOfJobWith({ running: true, last_asked: 12 })
      const ended = briefOfJobWith({ brief: writtenBriefWith() })
      const reads = [briefOfJobWith(), ended]
      stubPage('working-key', {
        'GET /api/usage': () => {
          usageReads += 1
          return json(200, usageReads === 1 ? NOTHING_USED : ONE_BRIEF_USED)
        },
        'POST /api/leads/search': () => json(200, leadsBody([lead(7, 'Tide Clerk')])),
        'GET /api/marks?kind=applied&offset=0': () =>
          marksAnswer(200, { marks: [markWith({ posting_id: 7 })], total: 1 }),
        'GET /api/leads/7/brief': () => briefAnswer(200, reads.shift() ?? ended),
        'POST /api/leads/7/brief': () => briefAnswer(202, running),
      })
      render(<Account />)
      await act(() => vi.advanceTimersByTimeAsync(0))
      expect(usageReads).toBe(1)

      const jobs = within(screen.getByRole('region', { name: list }))
      fireEvent.click(jobs.getByRole('button', { name: /^Write a brief about/ }))
      await act(() => vi.advanceTimersByTimeAsync(0))
      fireEvent.click(jobs.getByRole('button', { name: /^Write it now/ }))
      await act(() => vi.advanceTimersByTimeAsync(0))
      await act(() => vi.advanceTimersByTimeAsync(2_000))

      const used = within(screen.getByRole('region', { name: 'What your key was used for' }))
      expect(used.getByRole('listitem')).toHaveTextContent('Briefs about your leads')
      expect(usageReads).toBe(2)
    },
  )

  it.each(['Your leads', 'Jobs you applied to'])(
    'reads what the key was used for again once a resume tailored under "%s" has ended, and shows it',
    async (list) => {
      vi.useFakeTimers()
      clerk.signedIn = true
      clerk.getToken.mockResolvedValue('header.payload.signature')
      let usageReads = 0
      const ended = resumeOfJobWith({ resume: writtenResumeWith() })
      const reads = [resumeOfJobWith(), ended]
      stubPage('working-key', {
        'GET /api/usage': () => {
          usageReads += 1
          return json(200, usageReads === 1 ? NOTHING_USED : ONE_RESUME_USED)
        },
        'POST /api/leads/search': () => json(200, leadsBody([lead(7, 'Tide Clerk')])),
        'GET /api/marks?kind=applied&offset=0': () =>
          marksAnswer(200, { marks: [markWith({ posting_id: 7 })], total: 1 }),
        'GET /api/leads/7/resume': () => resumeAnswer(200, reads.shift() ?? ended),
        'POST /api/leads/7/resume': () => resumeAnswer(202, resumeOfJobWith({ running: true, last_asked: 21 })),
      })
      render(<Account />)
      await act(() => vi.advanceTimersByTimeAsync(0))

      const jobs = within(screen.getByRole('region', { name: list }))
      fireEvent.click(jobs.getByRole('button', { name: /^Tailor my resume for/ }))
      await act(() => vi.advanceTimersByTimeAsync(0))
      fireEvent.click(jobs.getByRole('button', { name: /^Write it now/ }))
      await act(() => vi.advanceTimersByTimeAsync(0))
      await act(() => vi.advanceTimersByTimeAsync(2_000))

      const used = within(screen.getByRole('region', { name: 'What your key was used for' }))
      expect(used.getByRole('listitem')).toHaveTextContent('Resumes tailored for your jobs')
      expect(usageReads).toBe(2)
    },
  )

  describe('when a run ends', () => {
    const CHECKED = 'Anthropic key ending in wxyz, checked Nov 7, 2026'
    const STOPPED = 'Anthropic key ending in wxyz, stopped working Dec 24, 2026'
    const KEY = {
      provider: 'anthropic',
      last_four: 'wxyz',
      checked_at: '2026-11-07T12:00:00Z',
      usable: true,
      failure: null,
      failed_at: null,
      scoring_stopped: null,
      scoring_stopped_at: null,
    } satisfies SavedModelKeyBody
    const NO_KEY = new Response(JSON.stringify({ detail: 'no model key saved' }), { status: 404 })

    function keyMarked(failure: NonNullable<SavedModelKeyBody['failure']>): SavedModelKeyBody {
      return { ...KEY, failure, failed_at: '2026-12-24T15:00:00Z' }
    }

    /**
     * The page while one run goes on, which ends in `failure`. By then the service
     * holds `held`: the key as it was, marked where the failure is one it keeps on
     * the key, another, or none.
     */
    async function pageWithRun(
      run: Run,
      failure: FailureCode | null,
      held: SavedModelKeyBody | null,
    ) {
      let keyReads = 0
      let interviewReads = 0
      let over = false
      const ends = () => {
        over = true
      }
      const others: Record<string, () => Promise<Response>> = {
        'GET /api/model-key': () => {
          keyReads += 1
          const now = over ? held : KEY
          return now === null ? Promise.resolve(NO_KEY.clone()) : json(200, now)
        },
        'POST /api/leads/search': () => json(200, leadsBody([lead(7, 'Tide Clerk')])),
        ...run.routes(failure, ends),
      }
      stubInterviewService(
        {
          read: () => {
            interviewReads += 1
            if (run.name !== 'a turn of the interview') {
              return interviewAnswer(200, interviewWith())
            }
            if (interviewReads === 1) {
              return interviewAnswer(200, interviewWith({ status: 'running' }))
            }
            ends()
            return interviewAnswer(
              200,
              interviewWith(failure === null ? { status: 'waiting' } : { status: 'failed', failure }),
            )
          },
        },
        (url, init) => {
          if (url === MODEL_PROVIDERS_URL) {
            return providersAnswer()
          }
          const reply = others[`${init?.method ?? 'GET'} ${url}`]
          return (reply ?? never)()
        },
      )
      vi.useFakeTimers()
      clerk.signedIn = true
      clerk.getToken.mockResolvedValue('header.payload.signature')
      render(<Account />)
      await act(() => vi.advanceTimersByTimeAsync(0))
      if (run.press !== undefined) {
        const leads = within(screen.getByRole('region', { name: 'Your leads' }))
        fireEvent.click(leads.getByRole('button', { name: run.press }))
        await act(() => vi.advanceTimersByTimeAsync(0))
        fireEvent.click(leads.getByRole('button', { name: /^Write it now/ }))
        await act(() => vi.advanceTimersByTimeAsync(0))
      }
      const key = within(screen.getByRole('region', { name: 'Model key' }))
      expect(key.getByText(CHECKED)).toBeVisible()
      await act(() => vi.advanceTimersByTimeAsync(2_000))
      expect(over).toBe(true)
      return { key, keyReads: () => keyReads, interviewReads: () => interviewReads }
    }

    type Run = {
      name: string
      /** The button that opens what is written about the lead, where it is one. */
      press?: RegExp
      routes: (
        failure: FailureCode | null,
        ends: () => void,
      ) => Record<string, () => Promise<Response>>
    }

    const RUNS: Run[] = [
      {
        name: 'a question about the leads',
        routes: (failure, ends) => {
          let reads = 0
          return {
            'GET /api/questions/latest': () => {
              reads += 1
              if (reads === 1) {
                return questionsAnswer(200, questionsWith({ last: runningQuestion() }))
              }
              ends()
              const last = lastQuestionWith(failure === null ? {} : { answer: null, failure })
              return questionsAnswer(200, questionsWith({ last }))
            },
          }
        },
      },
      {
        name: 'a brief',
        press: /^Write a brief about/,
        routes: (failure, ends) => {
          let reads = 0
          return {
            'GET /api/leads/7/brief': () => {
              reads += 1
              if (reads === 1) {
                return briefAnswer(200, briefOfJobWith())
              }
              ends()
              const brief = failure === null ? writtenBriefWith() : null
              return briefAnswer(200, briefOfJobWith({ brief, last_asked: 12, failure }))
            },
            'POST /api/leads/7/brief': () =>
              briefAnswer(202, briefOfJobWith({ running: true, last_asked: 12 })),
          }
        },
      },
      {
        name: 'a tailored resume',
        press: /^Tailor my resume for/,
        routes: (failure, ends) => {
          let reads = 0
          return {
            'GET /api/leads/7/resume': () => {
              reads += 1
              if (reads === 1) {
                return resumeAnswer(200, resumeOfJobWith())
              }
              ends()
              const resume = failure === null ? writtenResumeWith() : null
              return resumeAnswer(200, resumeOfJobWith({ resume, last_asked: 12, failure }))
            },
            'POST /api/leads/7/resume': () =>
              resumeAnswer(202, resumeOfJobWith({ running: true, last_asked: 12 })),
          }
        },
      },
      { name: 'a turn of the interview', routes: () => ({}) },
    ]

    it.each(RUNS)('says that the key stopped working once $name failed on it', async (run) => {
      const { key, keyReads } = await pageWithRun(run, 'rejected', keyMarked('rejected'))

      expect(
        key.getByText('Anthropic stopped accepting this key. Nothing more is asked of a model until you save a new one.'),
      ).toBeVisible()
      expect(key.getByText(STOPPED)).toBeVisible()
      expect(key.queryByText(CHECKED)).toBeNull()
      expect(keyReads()).toBe(2)
    })

    it.each(RUNS)('has the interview read again what it is missing once $name failed on the key', async (run) => {
      const { interviewReads } = await pageWithRun(run, 'no-credit', keyMarked('no-credit'))

      expect(interviewReads()).toBe(run.name === 'a turn of the interview' ? 3 : 2)
    })

    // The service ends a run so when it finds, before a request, that the key the
    // run was started on is refused, replaced or removed.
    it.each(RUNS)('says that the key stopped working once $name ended on one refused elsewhere', async (run) => {
      const { key, keyReads } = await pageWithRun(run, 'key-gone', keyMarked('rejected'))

      expect(key.getByText(STOPPED)).toBeVisible()
      expect(key.queryByText(CHECKED)).toBeNull()
      expect(keyReads()).toBe(2)
    })

    it.each(RUNS)('names the key that took the place of the one $name was asked on', async (run) => {
      const { key, keyReads } = await pageWithRun(run, 'key-gone', {
        ...KEY,
        provider: 'google',
        last_four: 'efgh',
      })

      expect(key.getByText('Google key ending in efgh, checked Nov 7, 2026')).toBeVisible()
      expect(key.queryByText(CHECKED)).toBeNull()
      expect(keyReads()).toBe(2)
    })

    it.each(RUNS)('says that no key is saved once $name ended on one removed elsewhere', async (run) => {
      const { key, keyReads, interviewReads } = await pageWithRun(run, 'key-gone', null)

      expect(key.getByText('No key saved')).toBeVisible()
      expect(key.queryByText(CHECKED)).toBeNull()
      expect(keyReads()).toBe(2)
      expect(interviewReads()).toBe(run.name === 'a turn of the interview' ? 3 : 2)
    })

    it.each(RUNS)('leaves the key as it was read when $name ended for another reason', async (run) => {
      const { key, keyReads } = await pageWithRun(run, 'rate-limited', KEY)

      expect(key.getByText(CHECKED)).toBeVisible()
      expect(keyReads()).toBe(1)
    })

    it.each(RUNS)('leaves the key as it was read when $name ended well', async (run) => {
      const { key, keyReads } = await pageWithRun(run, null, KEY)

      expect(key.getByText(CHECKED)).toBeVisible()
      expect(keyReads()).toBe(1)
    })

    // A run that ended on the page is heard of above. The service can also have
    // stopped using the key for something this page never saw, as the ratings do.
    describe('or was refused before it began', () => {
      const REFUSED = 'This needs a working key saved first.'
      const refused = () => interviewAnswer(409, { detail: REFUSED })

      const ASKS: {
        name: string
        interview?: InterviewBody
        routes?: Record<string, () => Promise<Response>>
        ask: () => Promise<void>
      }[] = [
        {
          name: 'a question about the leads',
          routes: {
            'GET /api/questions/latest': () => questionsAnswer(200, questionsWith()),
            'POST /api/questions': refused,
          },
          ask: async () => {
            const panel = within(screen.getByRole('region', { name: 'Ask about your leads' }))
            fireEvent.change(panel.getByRole('textbox'), { target: { value: 'Which first?' } })
            fireEvent.click(panel.getByRole('button', { name: /^Ask/ }))
            await act(() => vi.advanceTimersByTimeAsync(0))
          },
        },
        {
          name: 'a brief',
          routes: {
            'GET /api/leads/7/brief': () => briefAnswer(200, briefOfJobWith()),
            'POST /api/leads/7/brief': refused,
          },
          ask: () => writes('Your leads', /^Write a brief about/),
        },
        {
          name: 'a tailored resume',
          routes: {
            'GET /api/leads/7/resume': () => resumeAnswer(200, resumeOfJobWith()),
            'POST /api/leads/7/resume': refused,
          },
          ask: () => writes('Your leads', /^Tailor my resume for/),
        },
        {
          name: 'a brief about a job applied to',
          routes: {
            'GET /api/leads/7/brief': () => briefAnswer(200, briefOfJobWith()),
            'POST /api/leads/7/brief': refused,
          },
          ask: () => writes('Jobs you applied to', /^Write a brief about/),
        },
        {
          name: 'the start of the interview',
          interview: interviewWith(),
          ask: () => presses('Interview', 'Start the interview'),
        },
        {
          name: 'an answer in the interview',
          interview: interviewWith({
            status: 'waiting',
            question: 'What do you do?',
            step: '1',
            entries: [{ kind: 'interviewer', text: 'What do you do?' }],
          }),
          ask: async () => {
            const panel = within(screen.getByRole('region', { name: 'Interview' }))
            fireEvent.change(panel.getByRole('textbox'), { target: { value: 'I dredge.' } })
            await presses('Interview', /^Send/)
          },
        },
        {
          name: 'another try at a turn of the interview',
          interview: interviewWith({ status: 'failed', failure: 'rate-limited' }),
          ask: () => presses('Interview', 'Try again'),
        },
      ]

      async function presses(region: string, name: string | RegExp): Promise<void> {
        const panel = within(screen.getByRole('region', { name: region }))
        fireEvent.click(panel.getByRole('button', { name }))
        await act(() => vi.advanceTimersByTimeAsync(0))
      }

      async function writes(region: string, name: RegExp): Promise<void> {
        await presses(region, name)
        await presses(region, /^Write it now/)
      }

      it.each(ASKS)('says that the key stopped working once $name was refused for it', async (one) => {
        let keyReads = 0
        const others: Record<string, () => Promise<Response>> = {
          'GET /api/model-key': () => {
            keyReads += 1
            return json(200, keyReads === 1 ? KEY : keyMarked('no-credit'))
          },
          'GET /api/usage': () => json(200, NOTHING_USED),
          'POST /api/leads/search': () => json(200, leadsBody([lead(7, 'Tide Clerk')])),
          'GET /api/marks?kind=applied&offset=0': () =>
            marksAnswer(200, { marks: [markWith()], total: 1 }),
          ...one.routes,
        }
        const fetchMock = stubInterviewService(
          {
            read: () => interviewAnswer(200, one.interview ?? interviewWith()),
            start: refused,
            answer: refused,
            retry: refused,
          },
          (url, init) => {
            if (url === MODEL_PROVIDERS_URL) {
              return providersAnswer()
            }
            const reply = others[`${init?.method ?? 'GET'} ${url}`]
            return (reply ?? never)()
          },
        )
        vi.useFakeTimers()
        clerk.signedIn = true
        clerk.getToken.mockResolvedValue('header.payload.signature')
        render(<Account />)
        await act(() => vi.advanceTimersByTimeAsync(0))
        const key = within(screen.getByRole('region', { name: 'Model key' }))
        expect(key.getByText(CHECKED)).toBeVisible()

        await one.ask()

        expect(screen.getByText(REFUSED)).toBeVisible()
        expect(key.getByText(STOPPED)).toBeVisible()
        expect(key.queryByText(CHECKED)).toBeNull()
        expect(keyReads).toBe(2)
        // Nothing was asked of a model, so nothing more was used.
        expect(fetchMock.mock.calls.filter(([url]) => url === '/api/usage')).toHaveLength(1)
      })
    })

    it('says that the key is fine, and tells the interview nothing, when the service left it so', async () => {
      const [question] = RUNS
      const { key, keyReads, interviewReads } = await pageWithRun(question!, 'no-credit', KEY)

      expect(key.getByText(CHECKED)).toBeVisible()
      expect(keyReads()).toBe(2)
      expect(interviewReads()).toBe(1)
    })
  })

  it('keeps what is typed over a tailored resume when its job is shown in the other list', async () => {
    vi.useFakeTimers()
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    stubPage('working-key', {
      'POST /api/leads/search': () => json(200, leadsBody([lead(7, 'Tide Clerk')])),
      'GET /api/marks?kind=applied&offset=0': () =>
        marksAnswer(200, { marks: [markWith({ posting_id: 7 })], total: 1 }),
      'GET /api/leads/7/resume': () =>
        resumeAnswer(200, resumeOfJobWith({ resume: writtenResumeWith() })),
    })
    render(<Account />)
    await act(() => vi.advanceTimersByTimeAsync(0))
    const open = async (list: string) => {
      const jobs = within(screen.getByRole('region', { name: list }))
      fireEvent.click(jobs.getByRole('button', { name: /^Tailor my resume for/ }))
      await act(() => vi.advanceTimersByTimeAsync(0))
      return jobs
    }

    const leads = await open('Your leads')
    fireEvent.click(leads.getByRole('button', { name: /^Change the text/ }))
    fireEvent.change(leads.getByRole('textbox', { name: /tailored/i }), {
      target: { value: 'Typed among the leads' },
    })
    const applied = await open('Jobs you applied to')

    expect(applied.getByRole('textbox', { name: /tailored/i })).toHaveValue('Typed among the leads')
    expect(screen.queryByText(/^What you typed over/)).not.toBeInTheDocument()
  })

  it('shows what is typed over a tailored resume among the leads only once no list has its job', async () => {
    vi.useFakeTimers()
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    let leads = [lead(7, 'Tide Clerk')]
    let marks = [markWith({ posting_id: 7 })]
    stubPage('working-key', {
      'POST /api/leads/search': () => json(200, leadsBody(leads)),
      'GET /api/marks?kind=applied&offset=0': () =>
        marksAnswer(200, { marks, total: marks.length }),
      'GET /api/leads/7/resume': () =>
        resumeAnswer(200, resumeOfJobWith({ resume: writtenResumeWith() })),
    })
    render(<Account />)
    await act(() => vi.advanceTimersByTimeAsync(0))
    const readAgain = async () => {
      act(() => {
        document.dispatchEvent(new Event('visibilitychange'))
      })
      await act(() => vi.advanceTimersByTimeAsync(0))
    }
    const jobs = within(screen.getByRole('region', { name: 'Your leads' }))
    fireEvent.click(jobs.getByRole('button', { name: /^Tailor my resume for/ }))
    await act(() => vi.advanceTimersByTimeAsync(0))
    fireEvent.click(jobs.getByRole('button', { name: /^Change the text/ }))
    fireEvent.change(jobs.getByRole('textbox', { name: /tailored/i }), {
      target: { value: 'Typed among the leads' },
    })

    leads = []
    await readAgain()
    expect(jobs.queryByRole('button', { name: /^Tailor my resume for/ })).not.toBeInTheDocument()
    expect(screen.queryByText(/^What you typed over/)).not.toBeInTheDocument()

    marks = []
    await readAgain()
    expect(jobs.getByText(/^What you typed over the tailored resume for Tide Clerk/)).toBeVisible()
    expect(jobs.getByText('Typed among the leads')).toBeInTheDocument()
  })

  describe('while the job a resume was typed over goes from one list to the other', () => {
    const KEPT = /^What you typed over the tailored resume for Tide Clerk/
    const LEADS = 'Your leads'
    const APPLIED = 'Jobs you applied to'

    /** The page with a text typed over the resume of a job in `from`, whose service moves it on a press. */
    async function typedIn(from: string) {
      vi.useFakeTimers()
      clerk.signedIn = true
      clerk.getToken.mockResolvedValue('header.payload.signature')
      let isLead = from === LEADS
      const mark = markWith({ posting_id: 7, lead: lead(7, 'Tide Clerk') })
      // The answers held back, by the list they are for; the others come at once.
      const waiting = new Map<string, (answer: () => Promise<Response>) => void>()
      const holding = new Set<string>()
      const answers: Record<string, () => Promise<Response>> = {
        [LEADS]: () =>
          json(200, isLead ? leadsBody([lead(7, 'Tide Clerk')]) : leadsBody([])),
        [APPLIED]: () =>
          marksAnswer(200, isLead ? { marks: [], total: 0 } : { marks: [mark], total: 1 }),
      }
      const answer = (list: string) => (): Promise<Response> =>
        holding.has(list)
          ? new Promise((resolve) => {
              waiting.set(list, (reply) => {
                resolve(reply())
              })
            })
          : answers[list]!()
      stubPage('working-key', {
        'POST /api/leads/search': answer(LEADS),
        'GET /api/marks?kind=applied&offset=0': answer(APPLIED),
        'GET /api/leads/7/resume': () =>
          resumeAnswer(200, resumeOfJobWith({ resume: writtenResumeWith() })),
        'PUT /api/marks/7': () => {
          isLead = false
          return marksAnswer(200, mark)
        },
        [`DELETE /api/marks/7?marked_at=${encodeURIComponent(mark.marked_at)}`]: () => {
          isLead = true
          return undoneAnswer()
        },
      })
      render(<Account />)
      const settle = () => act(() => vi.advanceTimersByTimeAsync(0))
      await settle()
      const inList = (list: string) => within(screen.getByRole('region', { name: list }))
      const press = async (list: string, name: RegExp) => {
        fireEvent.click(inList(list).getByRole('button', { name }))
        await settle()
      }
      await press(from, /^Tailor my resume for/)
      await press(from, /^Change the text/)
      fireEvent.change(inList(from).getByRole('textbox', { name: /tailored/i }), {
        target: { value: 'Typed by hand' },
      })
      return {
        hold: (list: string) => holding.add(list),
        /** Lets the answer held for a list come, as the service gives it or as told. */
        letGo: async (list: string, reply = answers[list]!) => {
          holding.delete(list)
          waiting.get(list)!(reply)
          await settle()
        },
        comeBack: async () => {
          act(() => {
            document.dispatchEvent(new Event('visibilitychange'))
          })
          await settle()
        },
        press,
        inList,
        statusLine: () => inList(LEADS).getAllByRole('status')[0],
      }
    }

    it('says nothing of the text when an application is undone, until the leads are read', async () => {
      const { hold, letGo, press, inList, statusLine } = await typedIn(APPLIED)
      hold(LEADS)
      await press(APPLIED, /^Undo the mark on/)

      expect(inList(APPLIED).queryByRole('button', { name: /^Undo the mark/ })).toBeNull()
      expect(screen.queryByText(KEPT)).not.toBeInTheDocument()
      expect(statusLine()).not.toHaveTextContent('is kept, above the leads')

      await letGo(LEADS)
      expect(screen.queryByText(KEPT)).not.toBeInTheDocument()
      await press(LEADS, /^Tailor my resume for/)
      expect(inList(LEADS).getByRole('textbox', { name: /tailored/i })).toHaveValue('Typed by hand')
    })

    it('shows the text above the leads when the read that could bring its job back fails', async () => {
      const { hold, letGo, comeBack, press, statusLine } = await typedIn(APPLIED)
      hold(LEADS)
      await press(APPLIED, /^Undo the mark on/)
      await letGo(LEADS, () => Promise.resolve(Response.json({}, { status: 500 })))

      expect(screen.getByText(KEPT)).toBeVisible()
      expect(statusLine()).toHaveTextContent('is kept, above the leads.')

      hold(LEADS)
      await comeBack()
      expect(screen.getByText(KEPT)).toBeVisible()
      await letGo(LEADS)
      expect(screen.queryByText(KEPT)).not.toBeInTheDocument()
    })

    it('says nothing of the text when a lead is marked during a read, until the applications are read', async () => {
      const { hold, letGo, comeBack, press, inList, statusLine } = await typedIn(LEADS)
      hold(LEADS)
      await comeBack()
      hold(APPLIED)
      await press(LEADS, /^I applied to/)
      await letGo(LEADS)

      expect(inList(LEADS).queryByRole('button', { name: /^(Undo|I) appl/ })).toBeNull()
      expect(screen.queryByText(KEPT)).not.toBeInTheDocument()
      expect(statusLine()).not.toHaveTextContent('is kept, above the leads')

      await letGo(APPLIED)
      expect(screen.queryByText(KEPT)).not.toBeInTheDocument()
      await press(APPLIED, /^Tailor my resume for/)
      expect(inList(APPLIED).getByRole('textbox', { name: /tailored/i })).toHaveValue(
        'Typed by hand',
      )
    })
  })

  it('moves to the box to ask about a lead, or a job applied to, and names the job there', async () => {
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    const user = userEvent.setup()
    stubFullPage()
    render(<Account />)
    const leads = within(screen.getByRole('region', { name: 'Your leads' }))
    const applied = within(screen.getByRole('region', { name: 'Jobs you applied to' }))
    const passed = within(screen.getByRole('region', { name: 'Jobs you passed on' }))
    const box = screen.getByLabelText('Your question')

    const ofLead = await leads.findByRole('button', { name: /^Ask about this job: Staff Engineer,/ })
    expect(ofLead).toHaveTextContent(/^Ask about this job$/)
    // A screen reader reads the box, and what describes it, as focus comes to it.
    let namedByThen = false
    box.addEventListener('focus', () => {
      namedByThen = box.matches('[aria-describedby*=" "]')
    })
    await user.click(ofLead)
    expect(box).toHaveFocus()
    expect(namedByThen).toBe(true)
    expect(box).toHaveAccessibleDescription(/^About Staff Engineer, /)

    await user.click(
      await applied.findByRole('button', { name: /^Ask about this job: Harbour Engineer,/ }),
    )
    expect(box).toHaveFocus()
    expect(box).toHaveAccessibleDescription(/^About Harbour Engineer, /)

    await passed.findByText('Press Operator')
    expect(passed.queryByRole('button', { name: /^Ask about/ })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Take this job off' }))
    expect(box).toHaveFocus()
    expect(box).toHaveAccessibleDescription(/^0 of 500/)
  })

  it('goes back to the title of the job it was asked about, however long Enter is held, or to the leads once that has left the page', async () => {
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    const user = userEvent.setup()
    stubFullPage()
    render(<Account />)
    const applied = within(screen.getByRole('region', { name: 'Jobs you applied to' }))
    const back = () => screen.getByRole('button', { name: 'Back to this job' })
    const ofJob = await applied.findByRole('button', {
      name: /^Ask about this job: Harbour Engineer,/,
    })

    // Safari gives no focus to a button that is pressed.
    fireEvent.click(ofJob)
    back().focus()
    await user.keyboard('{Enter>6/}')
    const title = applied.getByRole('heading', { level: 3, name: 'Harbour Engineer' })
    expect(title).toHaveFocus()

    title.remove()
    await user.click(back())
    expect(screen.getByRole('heading', { level: 2, name: 'Your leads' })).toHaveFocus()
  })

  it('reads the leads again once the weights are saved, and shows them in their new order', async () => {
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    const user = userEvent.setup()
    const weights = { fit: 35, newness: 25, pay: 15, place: 15 }
    let leadsReads = 0
    stubPage('working-key', {
      'GET /api/lead-weights': () => json(200, { weights, defaults: weights }),
      'PUT /api/lead-weights': () => json(200, { weights, defaults: weights }),
      'POST /api/leads/search': () => {
        leadsReads += 1
        const shown = [lead(1, 'Platform Lead'), lead(2, 'Staff Engineer')]
        return json(200, leadsBody(leadsReads === 1 ? shown : shown.toReversed()))
      },
    })
    render(<Account />)
    const ranked = screen.getByRole('region', { name: 'How your leads are ranked' })
    const list = within(await screen.findByRole('list', { name: 'Your leads, best first' }))
    const titles = () => list.getAllByRole('link').map((link) => link.textContent)
    expect(titles()).toEqual(['Platform Lead', 'Staff Engineer'])
    expect(leadsReads).toBe(1)

    await user.click(await within(ranked).findByRole('button', { name: 'Save weights' }))
    await within(ranked).findByText('Weights saved')

    await vi.waitFor(() => {
      expect(titles()).toEqual(['Staff Engineer', 'Platform Lead'])
    })
    expect(leadsReads).toBe(2)
  })

  it('shows a lead marked or undone in each place that says so, with no reload', async () => {
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    const user = userEvent.setup()
    const harbour = lead(7, 'Harbour Engineer')
    let marks: Mark[] = []
    stubPage('working-key', {
      'POST /api/leads/search': () =>
        json(200, marks.length === 0 ? leadsBody([harbour]) : leadsBody([])),
      'GET /api/marks?kind=applied&offset=0': () =>
        marksAnswer(200, { marks, total: marks.length }),
      'GET /api/marks?kind=passed&offset=0': () => marksAnswer(200, { marks: [], total: 0 }),
      'GET /api/links': () =>
        linksAnswer(200, { links: [openLink({ marked: marks[0]?.kind ?? null })] }),
      'PUT /api/marks/7': () => {
        marks = [markWith({ lead: harbour })]
        return marksAnswer(200, marks[0])
      },
      'DELETE /api/marks/7?marked_at=2026-11-07T12%3A00%3A00Z': () => {
        marks = []
        return undoneAnswer()
      },
    })
    render(<Account />)
    const leads = within(screen.getByRole('region', { name: 'Your leads' }))
    const applied = within(screen.getByRole('region', { name: 'Jobs you applied to' }))
    const links = within(screen.getByRole('region', { name: 'Add a job by its link' }))
    expect(await applied.findByText(/^None yet\./)).toBeInTheDocument()

    await user.click(await leads.findByRole('button', { name: /^I applied to Harbour Engineer/ }))

    expect(await applied.findByRole('link', { name: 'Harbour Engineer' })).toBeInTheDocument()
    expect(await links.findByText('You applied to this job.')).toBeInTheDocument()
    expect(leads.getByRole('button', { name: /^Undo applying to/ })).toBeInTheDocument()

    await user.click(applied.getByRole('button', { name: /^Undo the mark on/ }))

    expect(await leads.findByRole('button', { name: /^I applied to/ })).toBeInTheDocument()
    expect(await applied.findByText(/^None yet\./)).toBeInTheDocument()
    await vi.waitFor(() => {
      expect(links.queryByText('You applied to this job.')).not.toBeInTheDocument()
    })
  })

  it.each([
    ['that can be read', true, NEWER.applied],
    ['that cannot be read', false, `${NEWER.applied} Look among the jobs you applied to.`],
  ])('shows an application made in another tab, %s, when the undo of an older pass is refused', async (_, readable, said) => {
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    const user = userEvent.setup()
    let mark = markWith({ kind: 'passed', lead: lead(7, 'Harbour Engineer') })
    const undo = `DELETE /api/marks/7?marked_at=${encodeURIComponent(mark.marked_at)}`
    const marksOf = (kind: Mark['kind']) => () => {
      const marks = mark.kind === kind ? [mark] : []
      return marksAnswer(200, { marks, total: marks.length })
    }
    stubPage('working-key', {
      'POST /api/leads/search': () => json(200, leadsBody([])),
      'GET /api/marks?kind=applied&offset=0': marksOf('applied'),
      'GET /api/marks?kind=passed&offset=0': marksOf('passed'),
      'GET /api/leads/7/standing': () =>
        readable
          ? standingAnswer({ mark })
          : Promise.resolve(new Response(null, { status: 503 })),
      [undo]: () => newerMark(mark.kind),
    })
    render(<Account />)
    const passed = within(screen.getByRole('region', { name: 'Jobs you passed on' }))
    const applied = within(screen.getByRole('region', { name: 'Jobs you applied to' }))
    const undoButton = await passed.findByRole('button', { name: /^Undo the mark on/ })
    expect(await applied.findByText(/^None yet\./)).toBeInTheDocument()
    mark = { ...mark, kind: 'applied', marked_at: '2026-12-20T12:00:00Z' }

    await user.click(undoButton)

    expect(await applied.findByRole('link', { name: 'Harbour Engineer' })).toBeInTheDocument()
    expect(await passed.findByText(/^None yet\./)).toBeInTheDocument()
    expect(passed.getByRole('status')).toHaveTextContent(said)
  })

  it('reads the leads, the marks and the links again once a job is added by hand, and the jobs added again once a lead is marked', async () => {
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    const user = userEvent.setup()
    const reads: Record<string, number> = {}
    const counted = (what: string, body: () => Promise<Response>) => () => {
      reads[what] = (reads[what] ?? 0) + 1
      return body()
    }
    stubPage('working-key', {
      'POST /api/leads/search': counted('leads', () => json(200, leadsBody([lead(1, 'Platform Lead')]))),
      'GET /api/marks?kind=applied&offset=0': counted('applied', () =>
        marksAnswer(200, { marks: [], total: 0 }),
      ),
      'GET /api/marks?kind=passed&offset=0': counted('passed', () =>
        marksAnswer(200, { marks: [], total: 0 }),
      ),
      'GET /api/links': counted('links', () => linksAnswer(200, { links: [] })),
      'GET /api/own-jobs?offset=0': counted('own', () => ownJobsAnswer(200, { jobs: [], total: 0 })),
      'POST /api/own-jobs': () =>
        ownJobsAnswer(201, { posting_id: 41, title: 'Dock builder', company: 'Ottermere Example' }),
      'PUT /api/marks/1': () => marksAnswer(200, markWith({ posting_id: 1 })),
    })
    render(<Account />)
    const own = within(screen.getByRole('region', { name: 'Jobs you added' }))
    await own.findByText('None yet.')
    await screen.findByRole('button', { name: /^I applied to Platform Lead/ })
    await vi.waitFor(() => {
      expect(reads).toEqual({ leads: 1, applied: 1, passed: 1, links: 1, own: 1 })
    })

    await user.type(own.getByLabelText('Title'), 'Dock builder')
    await user.type(own.getByLabelText('Company'), 'Ottermere Example')
    await user.click(own.getByRole('button', { name: 'Add: this job' }))

    await vi.waitFor(() => {
      expect(reads).toEqual({ leads: 2, applied: 2, passed: 2, links: 2, own: 2 })
    })

    await user.click(screen.getByRole('button', { name: /^I applied to Platform Lead/ }))

    await vi.waitFor(() => {
      expect(reads.own).toBe(3)
    })
  })

  it('gives no two buttons the same name, whether every part loaded or none did', async () => {
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    const names = () =>
      screen
        .getAllByRole('button')
        .map((one) => one.getAttribute('aria-label') ?? one.textContent)
        .toSorted()
    stubFullPage()
    const { unmount } = render(<Account />)
    await screen.findByLabelText('Your resume’s text')
    expect(names()).toEqual([...new Set(names())])
    unmount()

    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.resolve(new Response('{"detail":"down"}', { status: 500 }))),
    )
    render(<Account />)
    await screen.findByText('Could not load your links.')
    expect(names()).toEqual([...new Set(names())])
  })

  it('leaves a space between two buttons that stand side by side', async () => {
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    const user = userEvent.setup()
    stubFullPage()
    render(<Account />)
    await user.click(await screen.findByRole('button', { name: 'Delete the conversation' }))

    const touching = screen
      .getAllByRole('button')
      .filter((one) => one.nextSibling instanceof HTMLButtonElement)
      .map((one) => one.textContent)

    expect(touching).toEqual([])
  })

  it('puts the page away while the data is deleted, and asks nothing until the person starts again', async () => {
    // Any request, a read on a timer or on coming back included, would make the
    // person's row anew.
    vi.useFakeTimers()
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    const service = stubDeletion()
    render(<Account />)
    await act(() => vi.advanceTimersByTimeAsync(0))
    expect(screen.getByLabelText('Your resume’s text')).toBeInTheDocument()
    // A change whose answer never comes has the page ask how the lead stands.
    fireEvent.click(screen.getByRole('button', { name: /^Star Platform Lead/ }))
    await act(() => vi.advanceTimersByTimeAsync(0))
    expect(asked(service)).toContain('PUT /api/stars/1')

    fireEvent.click(screen.getByRole('button', { name: 'Delete my data' }))
    fireEvent.click(screen.getByRole('button', { name: 'Delete everything: your data' }))
    expect(headings()).toEqual(['Delete my data'])
    service.mockClear()
    await comesBackLater()
    expect(asked(service)).toEqual(['DELETE /api/me'])

    await service.answer(204)
    const said = screen.getByRole('heading', { name: 'Your data is deleted' })
    expect(headings()).toEqual(['Your data is deleted'])
    expect(said).toHaveFocus()
    expect(screen.getByText(/Close any other tab that has this service open/)).toBeInTheDocument()
    // Whose key it was is not asked again, now that nothing may be asked.
    expect(screen.getByRole('region', { name: 'Your data is deleted' })).toHaveTextContent(
      'Turn your Google key off on Google’s credentials page too: it goes on working until you do.',
    )
    expect(screen.getByRole('link', { name: 'credentials page' })).toHaveAttribute(
      'href',
      GOOGLE.turn_off_page.address,
    )
    expect(screen.getByRole('button', { name: 'Open user menu' })).toBeInTheDocument()
    await comesBackLater()
    expect(asked(service)).toEqual(['DELETE /api/me'])

    fireEvent.click(screen.getByRole('button', { name: 'Start again' }))
    await act(() => vi.advanceTimersByTimeAsync(0))
    expect(headings()).toContain('Your profile')
    expect(screen.getByText('Confirming your sign-in with the service…')).toHaveFocus()
    expect(asked(service)).toContain('GET /api/me')
  })

  it('brings the page back when the data was not deleted and the person keeps it', async () => {
    vi.useFakeTimers()
    clerk.signedIn = true
    clerk.getToken.mockResolvedValue('header.payload.signature')
    const service = stubDeletion()
    render(<Account />)
    await act(() => vi.advanceTimersByTimeAsync(0))

    fireEvent.click(screen.getByRole('button', { name: 'Delete my data' }))
    fireEvent.click(screen.getByRole('button', { name: 'Delete everything: your data' }))
    await act(() => vi.advanceTimersByTimeAsync(0))
    service.mockClear()
    await service.answer(500)
    expect(screen.getByRole('alert')).toHaveTextContent(
      /^The service did not say that it was done, so your data may have been deleted or not,/,
    )
    await comesBackLater()
    expect(asked(service)).toEqual([])

    fireEvent.click(screen.getByRole('button', { name: 'Keep it: your data' }))
    await act(() => vi.advanceTimersByTimeAsync(0))
    expect(headings()).toContain('Your profile')
    expect(screen.getByRole('button', { name: 'Delete my data' })).toHaveFocus()
    expect(asked(service)).toContain('GET /api/profile')
  })

  it('shows no profile, no leads, no links and nothing filtered out when signed out', () => {
    clerk.signedIn = false

    render(<Account />)

    expect(screen.getByRole('button', { name: 'Sign in' })).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Your profile' })).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Your leads' })).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Add a job by its link' })).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Filtered out' })).not.toBeInTheDocument()
  })
})
