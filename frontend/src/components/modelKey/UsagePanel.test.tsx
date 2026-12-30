import { act, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { UsageBody, UsageLine } from '../../api/usage.ts'
import { never } from '../../test/requests.ts'
import { dayText } from '../wording/dayText.ts'
import { UsagePanel } from './UsagePanel.tsx'

// Clerk replaced by a stand-in that hands out a session token, so no test
// reaches Clerk's servers.
const clerk = vi.hoisted(() => ({
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken: clerk.getToken }),
}))

const HEADING = 'What your key was used for'
const LOADING = 'Loading what your key was used for…'
const NOT_LOADED = 'Could not load what your key was used for.'
const NOT_REFRESHED = 'Could not refresh what your key was used for.'
const NOTHING_YET = 'Nothing has been counted yet.'

const RATING: UsageLine = {
  purpose: 'scoring',
  model: 'claude-opus-5-5',
  calls: 28,
  input_tokens: 74_100,
  cache_read_tokens: 60_200,
  cache_write_tokens: 2_600,
  output_tokens: 21_400,
  estimated_cents: 123,
}
const INTERVIEW: UsageLine = {
  purpose: 'interview',
  model: 'claude-opus-5-5',
  calls: 1,
  input_tokens: 900,
  cache_read_tokens: 0,
  cache_write_tokens: 0,
  output_tokens: 86,
  estimated_cents: 0,
}

const BY_ANTHROPIC: UsageBody['priced_by'][number] = {
  name: 'Anthropic',
  prices_read_on: '2026-12-24',
  usage_page: 'https://platform.claude.com/spending/api-usage',
}
const BY_GOOGLE: UsageBody['priced_by'][number] = {
  name: 'Google',
  prices_read_on: '2026-12-20',
  usage_page: 'https://aistudio.google.com/usage',
}

function usage(lines: UsageLine[], others: Partial<UsageBody> = {}): Promise<Response> {
  const body: UsageBody = {
    days: 30,
    lines,
    estimated_cents: 123,
    some_costs_missing: false,
    priced_by: [BY_ANTHROPIC],
    counted_since: '2026-11-26',
    ...others,
  }
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }))
}

const nothing = (countedSince: string | null) =>
  usage([], { estimated_cents: null, counted_since: countedSince })
const down = () => Promise.resolve(new Response('{"detail":"down"}', { status: 503 }))

// A reply the test sends when it chooses, after reading the page meanwhile.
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

// Answers each request with the next reply in turn, then never.
function service(...replies: Array<() => Promise<Response>>) {
  const fetchMock = vi.fn((_url: string) => {
    const reply = replies.shift()
    return (reply ?? never)()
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

async function opened(): Promise<ReturnType<typeof userEvent.setup>> {
  const user = userEvent.setup()
  render(<UsagePanel />)
  await settle()
  return user
}

const panel = () => screen.getByRole('region', { name: HEADING })
const alert = () => within(panel()).getByRole('alert')

function lines(): (string | null)[] {
  return within(panel())
    .getAllByRole('listitem')
    .map((item) => item.textContent)
}

beforeEach(() => {
  // The last 30 days are then December 12 to January 10.
  vi.useFakeTimers({ now: new Date('2027-01-10T12:00:00Z'), toFake: ['Date'] })
  clerk.getToken.mockReset()
  clerk.getToken.mockResolvedValue('header.payload.signature')
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('what the key was used for', () => {
  it('says it is loading, then what each use came to, in figures that are plainly about', async () => {
    const later = laterAnswer()
    service(() => later.reply)
    await opened()
    expect(within(panel()).getByRole('status')).toHaveTextContent(LOADING)
    expect(alert()).toBeEmptyDOMElement()

    later.send(usage([RATING, INTERVIEW]))
    await settle()

    expect(within(panel()).getByRole('status')).toBeEmptyDOMElement()
    expect(panel()).toHaveTextContent('In the last 30 days it came to about $1.20.')
    // The rating's three counts of what was read are one figure here.
    expect(lines()).toEqual([
      'Rating postings, with claude-opus-5-5: about $1.20. 28 requests, about 140,000 tokens read and about 21,000 written.',
      'Your interview, with claude-opus-5-5: less than one cent. 1 request, about 900 tokens read and about 86 written.',
    ])
  })

  it.each([
    [0, 'less than one cent'],
    [1, 'about $0.01'],
    [34, 'about $0.34'],
    [120, 'about $1.20'],
    [995, 'about $10'],
    [1_234, 'about $12'],
    [123_456, 'about $1,200'],
  ])('writes %i cents as %s', async (cents, words) => {
    service(() => usage([{ ...RATING, estimated_cents: cents }], { estimated_cents: cents }))

    await opened()

    expect(panel()).toHaveTextContent(`In the last 30 days it came to ${words}.`)
    expect(lines()[0]).toContain(`: ${words}. 28 requests`)
  })

  it('gives the counts of a model with no price, and says the total leaves it out', async () => {
    service(() =>
      usage([RATING, { ...INTERVIEW, model: 'some-other-model', estimated_cents: null }], {
        some_costs_missing: true,
      }),
    )

    await opened()

    expect(panel()).toHaveTextContent(
      'In the last 30 days it came to about $1.20, without what has no price known here.',
    )
    expect(lines()[1]).toBe(
      'Your interview, with some-other-model: no price known here. 1 request, about 900 tokens read and about 86 written.',
    )
  })

  it('gives no total when no price is known', async () => {
    service(() =>
      usage([{ ...RATING, estimated_cents: null }], {
        estimated_cents: null,
        some_costs_missing: true,
      }),
    )

    await opened()

    expect(panel()).toHaveTextContent('What it came to in the last 30 days is not known here.')
    expect(panel()).not.toHaveTextContent('$')
  })

  it.each([
    ['on the first of those days', '2026-12-12', 'in the last 30 days'],
    ['after it', '2026-12-13', `since ${dayText('2026-12-13')}`],
  ])('says how far back the total goes when counting began %s', async (_when, began, back) => {
    const others = { counted_since: began }
    service(
      () => usage([RATING], others),
      () =>
        usage([{ ...RATING, estimated_cents: null }], {
          ...others,
          estimated_cents: null,
          some_costs_missing: true,
        }),
    )

    await opened()
    expect(panel()).toHaveTextContent(
      `${back.charAt(0).toUpperCase()}${back.slice(1)} it came to about $1.20.`,
    )
    showPage('visible')
    await settle()
    expect(panel()).toHaveTextContent(`What it came to ${back} is not known here.`)
  })

  it('names no day that has not come where the person is', async () => {
    vi.stubEnv('TZ', 'America/New_York')
    vi.setSystemTime(new Date('2026-12-25T01:00:00Z'))
    service(() => usage([RATING], { counted_since: '2026-12-25' }))

    await opened()

    const today = dayText('2026-12-24')
    expect(panel()).toHaveTextContent(`Since ${today} it came to about $1.20.`)
    expect(panel()).toHaveTextContent(`only what this app asked for, since ${today}.`)
    expect(panel()).not.toHaveTextContent(dayText('2026-12-25'))
  })

  it("says what a token is, what is not in the estimate, and that the provider's own count is what is paid", async () => {
    service(() => usage([RATING]))

    await opened()

    expect(panel()).toHaveTextContent(/A token is a piece of a word, in English between half and three quarters of one/)
    expect(panel()).toHaveTextContent(
      /an estimate, from Anthropic’s prices on .*24.*2026.* counts only what this app asked for, since .*26.*2026/,
    )
    expect(panel()).toHaveTextContent(
      'A request that got no answer is not in it, though it may be charged for. What you pay goes by the provider’s own count, on Anthropic’s Usage page.',
    )
    expect(within(panel()).getByRole('link', { name: 'Anthropic’s Usage page' })).toHaveAttribute(
      'href',
      BY_ANTHROPIC.usage_page,
    )
  })

  it('names each provider whose prices it used, with their day and their own page', async () => {
    service(() => usage([RATING], { priced_by: [BY_ANTHROPIC, BY_GOOGLE] }))

    await opened()

    expect(panel()).toHaveTextContent(
      `an estimate, from Anthropic’s prices on ${dayText('2026-12-24')} and Google’s on ${dayText('2026-12-20')}. It counts`,
    )
    expect(panel()).toHaveTextContent('on Anthropic’s Usage page and Google’s Usage page.')
    const pages = within(panel()).getAllByRole('link')
    expect(pages.map((page) => page.getAttribute('href'))).toEqual([
      BY_ANTHROPIC.usage_page,
      BY_GOOGLE.usage_page,
    ])
  })

  it('says nothing of prices when none is known, and still what is not counted', async () => {
    service(() =>
      usage([{ ...RATING, estimated_cents: null }], {
        estimated_cents: null,
        some_costs_missing: true,
        priced_by: [],
      }),
    )

    await opened()

    expect(panel()).not.toHaveTextContent(/estimate|prices on/)
    expect(panel()).toHaveTextContent('This counts only what this app asked for, since')
    expect(panel()).toHaveTextContent('What you pay goes by the provider’s own count.')
    expect(within(panel()).queryByRole('link')).toBeNull()
  })

  it.each([
    ['ever', null, NOTHING_YET],
    ['lately', '2026-10-01', 'Nothing was counted in the last 30 days.'],
  ])('says in one line that nothing was counted %s', async (_when, countedSince, sentence) => {
    service(() => nothing(countedSince))

    await opened()

    expect(within(panel()).getByText(sentence)).toBeVisible()
    expect(within(panel()).queryByRole('list')).toBeNull()
    expect(panel()).not.toHaveTextContent(/estimate|token/)
  })

  it('shows a name of a model as text', async () => {
    const markup = '<img src=x onerror=alert(1)>'
    service(() => usage([{ ...RATING, model: markup }]))

    await opened()

    expect(lines()[0]).toContain(markup)
    expect(panel().querySelector('img')).toBeNull()
  })
})

describe('reading it', () => {
  it('says it could not load, holds Retry while it asks again, then moves focus to the heading', async () => {
    const retried = laterAnswer()
    const asked = service(down, () => retried.reply)
    const user = await opened()
    expect(alert()).toHaveTextContent(NOT_LOADED)

    const retry = within(panel()).getByRole('button', { name: 'Retry key usage' })
    await user.click(retry)
    await user.click(retry)

    expect(asked).toHaveBeenCalledTimes(2)
    expect(retry).toHaveFocus()
    expect(retry).toHaveAttribute('aria-disabled', 'true')
    expect(within(panel()).getByRole('status')).toHaveTextContent(LOADING)
    expect(alert()).toBeEmptyDOMElement()
    retried.send(usage([RATING]))
    await settle()
    expect(within(panel()).queryByRole('button')).toBeNull()
    expect(screen.getByRole('heading', { level: 2, name: HEADING })).toHaveFocus()
  })

  it('asks again as the page comes back into view, and keeps what is shown when that fails', async () => {
    const asked = service(() => usage([RATING]), () => usage([INTERVIEW]), down)
    await opened()

    showPage('hidden')
    await settle()
    expect(asked).toHaveBeenCalledTimes(1)
    showPage('visible')
    await settle()
    expect(asked).toHaveBeenCalledTimes(2)
    expect(lines()).toEqual([expect.stringContaining('Your interview')])
    showPage('visible')
    await settle()

    expect(alert()).toHaveTextContent(NOT_REFRESHED)
    expect(lines()).toEqual([expect.stringContaining('Your interview')])
  })

  it('never shows an older answer over a newer one', async () => {
    const older = laterAnswer()
    service(() => older.reply, () => usage([INTERVIEW]))
    await opened()
    showPage('visible')
    await settle()

    older.send(usage([RATING]))
    await settle()

    expect(lines()).toEqual([expect.stringContaining('Your interview')])
  })

  it('asks nothing of the service without a session token, and says to sign in', async () => {
    clerk.getToken.mockResolvedValue(null)
    const asked = service()

    await opened()

    expect(asked).not.toHaveBeenCalled()
    expect(alert()).toHaveTextContent('The service did not accept your sign-in. Sign in again.')
  })
})
