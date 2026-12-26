import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type {
  ModelKeyRefusedBody,
  NoModelKeyBody,
  RemovalRefusedBody,
  SavedModelKeyBody,
} from '../api/modelKey.ts'
import type { ModelProvider } from '../api/modelProviders.ts'
import {
  ANTHROPIC,
  GOOGLE,
  MODEL_PROVIDERS_URL,
  OFFERED,
  OPENAI,
  providersAnswer,
} from '../test/providerAnswers.ts'
import { Account } from './Account.tsx'
import { ModelKeyPanel } from './ModelKeyPanel.tsx'
import { timeOf } from './timeOf.ts'

// Clerk replaced by a stand-in, as in App.test.tsx, so no test reaches Clerk.
const clerk = vi.hoisted(() => ({
  signedIn: true,
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({
  ClerkLoading: () => null,
  ClerkFailed: () => null,
  Show: (props: { when: string; children: ReactNode }) =>
    (props.when === 'signed-in') === clerk.signedIn ? props.children : null,
  SignInButton: (props: { children: ReactNode }) => props.children,
  UserButton: () => <button type="button" aria-label="Open user menu" />,
  useAuth: () => ({
    isLoaded: true,
    isSignedIn: clerk.signedIn,
    getToken: clerk.getToken,
  }),
}))

const SESSION_TOKEN = 'header.payload.signature'
const KEY = 'sk-ant-api03-placeholder-wxyz'

const LOADING = 'Loading your model key…'
const NONE_SAVED = 'No key saved'
const CHECKING = 'Checking the key with Anthropic…'
const REMOVING = 'Removing the key…'
const REMOVED = 'Key removed'
const KEY_SAVED = 'Key saved'
const READ_FAILED = 'Could not load your model key.'
const SAVE_FAILED = 'Could not save the key. Try again.'
const NOT_SAVED_YET =
  'The key is not saved yet, and may still be being checked. Wait half a minute before you try again.'
const REMOVE_FAILED = 'Could not remove the key. Try again.'
const SAVE_UNSURE =
  'Could not tell whether the key was saved. Try again: it is safe to save it twice.'
const REMOVE_UNSURE =
  'Could not tell whether the key was removed. Try again: it is safe to press twice.'
// The service's own words, which the page shows as they came.
const REJECTED =
  'Anthropic did not accept that key. Is Anthropic the company that made it? If not, choose the company that did, and save the key again.'

const SAVED = {
  provider: 'anthropic',
  last_four: 'abcd',
  checked_at: '2026-11-07T12:00:00Z',
  usable: true,
  failure: null,
  failed_at: null,
  scoring_stopped: null,
  scoring_stopped_at: null,
} satisfies SavedModelKeyBody
const SAVED_LINE = 'Anthropic key ending in abcd, checked Nov 7, 2026'
const NEWLY_SAVED = {
  provider: 'anthropic',
  last_four: 'wxyz',
  checked_at: '2026-11-08T12:00:00Z',
  usable: true,
  failure: null,
  failed_at: null,
  scoring_stopped: null,
  scoring_stopped_at: null,
} satisfies SavedModelKeyBody
const NEWLY_SAVED_LINE = 'Anthropic key ending in wxyz, checked Nov 8, 2026'
// A key no longer used is dated by when it stopped, not when it was checked.
const STOPPED_LINE = 'Anthropic key ending in abcd, stopped working Nov 9, 2026'
const NONE = { detail: 'no model key saved' } satisfies NoModelKeyBody
const DAILY_LIMIT =
  'Scoring rates up to 100 new postings for you in any 24 hours, newest first, and Anthropic bills each one to this key, as it does your interview, the questions you ask about your leads, and the briefs and tailored resumes you ask for.'

type Reply = (init?: RequestInit) => Promise<Response>
type KeyReplies = { get?: Reply; put?: Reply; delete?: Reply }

// The key's route, answered per method as each test says; a method a test does
// not answer never answers. What is offered answers apart, and is not among the
// calls the mock given back has counted.
function service({ offered = () => providersAnswer(), ...replies }: KeyReplies & { offered?: Reply }) {
  const keyRoute = vi.fn((_url: string, init?: RequestInit) => {
    const method = (init?.method ?? 'GET').toLowerCase() as keyof KeyReplies
    const reply = replies[method]
    return reply === undefined ? new Promise<Response>(() => {}) : reply(init)
  })
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string, init?: RequestInit) =>
      url === MODEL_PROVIDERS_URL ? offered(init) : keyRoute(url, init),
    ),
  )
  return keyRoute
}

// A body the contract allows, typed so it changes when the backend's does.
function answer(
  status: number,
  body: SavedModelKeyBody | NoModelKeyBody | ModelKeyRefusedBody,
): Promise<Response> {
  return answerText(status, JSON.stringify(body))
}

function answerText(status: number, text: string): Promise<Response> {
  return Promise.resolve(
    new Response(text, {
      status,
      headers: { 'Content-Type': 'application/json' },
    }),
  )
}

function noContent(): Promise<Response> {
  return Promise.resolve(new Response(null, { status: 204 }))
}

function keyInput(name = 'Anthropic'): HTMLInputElement {
  return screen.getByLabelText<HTMLInputElement>(`${name} API key`)
}

// The choice of one of the three, by the start of its label.
function choice(name: string): HTMLInputElement {
  return screen.getByRole<HTMLInputElement>('radio', { name: new RegExp(`^${name}, `) })
}

function button(name: string): HTMLElement {
  return screen.getByRole('button', { name })
}

// Held, never disabled: a disabled button drops keyboard focus to the page.
function expectHeld(name: string): void {
  expect(button(name)).toHaveAttribute('aria-disabled', 'true')
  expect(button(name)).not.toBeDisabled()
}

function expectFree(name: string): void {
  expect(button(name)).toHaveAttribute('aria-disabled', 'false')
}

// Each reply once, in order, and then the last again and again.
function inTurn(...replies: Reply[]): Reply {
  return (init) => (replies.length > 1 ? replies.shift() : replies[0])?.(init) ?? noContent()
}

// A reply the test gives when it chooses, to look at the panel meanwhile.
function later(): { reply: Reply; give: (response: Response) => void } {
  let give: (response: Response) => void = () => {}
  const reply = () =>
    new Promise<Response>((resolve) => {
      give = resolve
    })
  return { reply, give: (response) => give(response) }
}

// The page shown again after another tab, once what it reads then has come.
async function comesBack(): Promise<void> {
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
  await act(async () => {
    document.dispatchEvent(new Event('visibilitychange'))
    await new Promise((resolve) => setTimeout(resolve, 0))
  })
}

// The steps to a key, folded or not, and the line that folds them.
function guide(): HTMLElement {
  const found = guideLine().closest('details')
  if (found === null) {
    throw new Error('nothing folds the steps to a key')
  }
  return found
}

function guideLine(): HTMLElement {
  return screen.getByText('How to get a key')
}

function callsWith(fetchMock: ReturnType<typeof service>, method: string) {
  return fetchMock.mock.calls.filter(
    ([, init]) => (init?.method ?? 'GET') === method,
  )
}

describe('ModelKeyPanel', () => {
  beforeEach(() => {
    clerk.signedIn = true
    clerk.getToken.mockReset()
    clerk.getToken.mockResolvedValue(SESSION_TOKEN)
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
    localStorage.clear()
    sessionStorage.clear()
  })

  it('shows it is loading, then that no key is saved, with the form to save one', async () => {
    const fetchMock = service({ get: () => answer(404, NONE) })

    render(<ModelKeyPanel />)

    expect(screen.getByText(LOADING)).toBeInTheDocument()
    expect(await screen.findByText(NONE_SAVED)).toBeInTheDocument()
    expect(keyInput()).toHaveAttribute('type', 'password')
    expect(keyInput()).toHaveAttribute('autocomplete', 'new-password')
    expectFree('Save key')
    expect(screen.getByRole('status')).toHaveTextContent(/^$/)
    expect(screen.getByRole('alert')).toHaveTextContent(/^$/)
    const [, init] = fetchMock.mock.calls[0]
    expect(new Headers(init?.headers).get('Authorization')).toBe(
      `Bearer ${SESSION_TOKEN}`,
    )
  })

  it('shows a saved key by its last four and check date, with Replace and Remove', async () => {
    service({ get: () => answer(200, SAVED) })

    render(<ModelKeyPanel />)

    expect(await screen.findByText(SAVED_LINE)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Replace key' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Remove key' })).toBeInTheDocument()
    expect(screen.queryByLabelText('Anthropic API key')).not.toBeInTheDocument()
  })

  it('says above the form how many postings a day scoring rates on the key, before one is saved', async () => {
    service({ get: () => answer(404, NONE) })

    render(<ModelKeyPanel />)

    const said = await screen.findByText(DAILY_LIMIT)
    expect(
      said.compareDocumentPosition(keyInput()) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy()
  })

  it('says with a saved key how many postings a day scoring rates on it', async () => {
    service({ get: () => answer(200, SAVED) })

    render(<ModelKeyPanel />)

    expect(await screen.findByText(SAVED_LINE)).toBeInTheDocument()
    expect(screen.getByText(DAILY_LIMIT)).toBeInTheDocument()
  })

  it.each([
    [
      'rejected',
      'Anthropic stopped accepting this key. Nothing more is asked of a model until you save a new one.',
    ],
    [
      'not-permitted',
      'This key can no longer use Claude Opus 5.5, the model this app runs. Nothing more is asked of a model until you save a new one.',
    ],
    [
      'no-credit',
      'This key’s account has run out of credit. Add credit, then save the key again: nothing more is asked of a model until you do.',
    ],
  ] as const)(
    'says above the saved key why nothing more is asked on it when the key is %s',
    async (failure, sentence) => {
      service({
        get: () =>
          answer(200, { ...SAVED, failure, failed_at: '2026-11-09T12:00:00Z' }),
      })

      render(<ModelKeyPanel />)

      const said = await screen.findByText(sentence)
      const line = screen.getByText(STOPPED_LINE)
      expect(screen.queryByText(SAVED_LINE)).not.toBeInTheDocument()
      expect(
        said.compareDocumentPosition(line) & Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy()
      expect(button('Replace key')).toBeInTheDocument()
    },
  )

  it('says nothing of a failure once a new key is saved', async () => {
    const sentence =
      'Anthropic stopped accepting this key. Nothing more is asked of a model until you save a new one.'
    service({
      get: () =>
        answer(200, {
          ...SAVED,
          failure: 'rejected',
          failed_at: '2026-11-09T12:00:00Z',
        }),
      put: () => answer(200, NEWLY_SAVED),
    })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    expect(await screen.findByText(sentence)).toBeInTheDocument()

    await user.click(button('Replace key'))
    await user.type(keyInput(), KEY)
    await user.click(button('Save key'))

    expect(await screen.findByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
    expect(screen.queryByText(sentence)).not.toBeInTheDocument()
  })

  describe('when scoring stopped on a key that still works', () => {
    const STOPPED_AT = '2026-11-09T12:00:00Z'
    const showing = (saved: Partial<SavedModelKeyBody>): void => {
      service({ get: () => answer(200, { ...SAVED, scoring_stopped_at: STOPPED_AT, ...saved }) })
      render(<ModelKeyPanel />)
    }

    it('says that a spending limit stopped it, and links the page where it is raised', async () => {
      showing({ scoring_stopped: 'spend-limit' })

      const line = await screen.findByText(/^Scoring last stopped on/)
      expect(line).toHaveTextContent(
        `Scoring last stopped on ${timeOf(new Date(STOPPED_AT))}: this key’s account has reached a spending limit, one you set or the one of its usage tier. Scoring goes on by itself once the limit lifts, or once you raise yours on Anthropic’s ${ANTHROPIC.limits_page.name}.`,
      )
      expect(within(line).getByRole('link', { name: ANTHROPIC.limits_page.name })).toHaveAttribute(
        'href',
        ANTHROPIC.limits_page.address,
      )
      expect(screen.getByText(SAVED_LINE)).toBeInTheDocument()
    })

    it('says that Google limiting requests may be for want of billing', async () => {
      showing({ provider: 'google', scoring_stopped: 'rate-limited' })

      expect(await screen.findByText(/^Scoring last stopped on/)).toHaveTextContent(
        `Scoring last stopped on ${timeOf(new Date(STOPPED_AT))}: Google was limiting requests on this key. Scoring tries again by itself. If this goes on, check that the key’s project has billing set up, in step 2 of How to get a key, below: Google may refuse one that has none in the same way.`,
      )
    })

    it('says both things a refusal for billing or country can mean', async () => {
      showing({ provider: 'google', scoring_stopped: 'billing-or-country' })

      expect(await screen.findByText(/^Scoring last stopped on/)).toHaveTextContent(
        `Scoring last stopped on ${timeOf(new Date(STOPPED_AT))}: Google refused the request. Either the key’s project has no billing set up, which step 2 of How to get a key, below, puts right, or Google does not serve the country this service asks from. If billing is set up, tell whoever runs this service. Scoring tries again by itself.`,
      )
    })

    it.each([
      ['rate-limited', /check that the key’s project has billing set up: Google may refuse/],
      ['billing-or-country', /Either the key’s project has no billing set up, or Google does not/],
    ] as const)(
      'points from %s to the step on billing only while the steps are Google’s',
      async (stop, alone) => {
        showing({ provider: 'google', scoring_stopped: stop })
        const user = userEvent.setup()
        const line = await screen.findByText(/^Scoring last stopped on/)
        await user.click(button('Replace key'))
        expect(line).toHaveTextContent(/step 2 of How to get a key, below/)

        await user.click(screen.getByRole('radio', { name: /^Anthropic/ }))

        expect(line).toHaveTextContent(alone)
        expect(line).not.toHaveTextContent(/step 2/)
      },
    )

    it('says so, and no longer, by what each return to the page finds', async () => {
      const stopped: SavedModelKeyBody = {
        ...SAVED,
        scoring_stopped: 'spend-limit',
        scoring_stopped_at: STOPPED_AT,
      }
      service({
        get: inTurn(
          () => answer(200, SAVED),
          () => answer(200, stopped),
          () => answer(200, SAVED),
        ),
      })
      render(<ModelKeyPanel />)
      expect(await screen.findByText(SAVED_LINE)).toBeInTheDocument()
      expect(screen.queryByText(/^Scoring last stopped on/)).not.toBeInTheDocument()

      await comesBack()
      expect(screen.getByText(/^Scoring last stopped on/)).toBeInTheDocument()

      await comesBack()
      expect(screen.queryByText(/^Scoring last stopped on/)).not.toBeInTheDocument()
    })

    it.each([
      ['another provider’s limit on requests, which passes', { scoring_stopped: 'rate-limited' }],
      [
        'a key that has failed since',
        { scoring_stopped: 'spend-limit', failure: 'rejected', failed_at: STOPPED_AT },
      ],
      ['a key that cannot be opened', { scoring_stopped: 'spend-limit', usable: false }],
    ] satisfies [string, Partial<SavedModelKeyBody>][])(
      'says nothing of it for %s',
      async (_, saved) => {
        showing(saved)

        expect(await screen.findByText(/key ending in abcd/)).toBeInTheDocument()
        expect(screen.queryByText(/Scoring last stopped/)).not.toBeInTheDocument()
      },
    )
  })

  it('asks for a key saved under an old encryption key to be entered again, with the form open', async () => {
    service({ get: () => answer(200, { ...SAVED, usable: false }) })

    render(<ModelKeyPanel />)

    expect(
      await screen.findByText(
        'Your saved key ending in abcd can no longer be used. Enter it again.',
      ),
    ).toBeInTheDocument()
    expect(screen.queryByText(SAVED_LINE)).not.toBeInTheDocument()
    expect(keyInput()).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save key' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Replace key' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Remove key' })).toBeInTheDocument()
  })

  it.each([
    ['the service fails', () => answerText(500, '{"detail": "down"}')],
    ['the request fails', () => Promise.reject(new TypeError('Failed to fetch'))],
  ])('says the key could not be loaded when %s', async (_case, reply) => {
    service({ get: reply })

    render(<ModelKeyPanel />)

    expect(await screen.findByText(READ_FAILED)).toBeInTheDocument()
    expect(screen.queryByText(NONE_SAVED)).not.toBeInTheDocument()
    expect(button('Try again to load your model key')).toBeInTheDocument()
  })

  it.each([
    ['refused', () => answerText(500, '{"detail": "down"}'), NOT_SAVED_YET],
    ['taken', () => answer(200, NEWLY_SAVED), NEWLY_SAVED_LINE],
  ])('leaves focus where the person has moved it when a key is %s', async (_name, reply, sentence) => {
    const save = later()
    service({ get: () => answer(404, NONE), put: save.reply })
    const user = userEvent.setup()
    render(
      <>
        <ModelKeyPanel />
        <input aria-label="Words" />
      </>,
    )
    await user.type(await screen.findByLabelText('Anthropic API key'), KEY)
    await user.click(button('Save key'))
    const words = screen.getByRole('textbox', { name: 'Words' })
    await user.type(words, 'mark')

    await act(async () => {
      save.give(await reply())
    })

    expect(await screen.findByText(sentence)).toBeInTheDocument()
    expect(words).toHaveFocus()
  })

  it('reads the key again on Try again, holding the button meanwhile, then focuses Replace', async () => {
    let reads = 0
    const reread = later()
    const fetchMock = service({
      get: () => {
        reads += 1
        return reads === 1 ? answerText(500, '{"detail": "down"}') : reread.reply()
      },
    })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    const alert = screen.getByRole('alert')
    const status = screen.getByRole('status')
    expect(await screen.findByText(READ_FAILED)).toBe(alert)

    await user.click(button('Try again to load your model key'))

    expect(status).toHaveTextContent(LOADING)
    expect(alert).toHaveTextContent(/^$/)
    expectHeld('Try again to load your model key')
    expect(button('Try again to load your model key')).toHaveFocus()
    await user.click(button('Try again to load your model key'))
    expect(callsWith(fetchMock, 'GET')).toHaveLength(2)

    await act(async () => {
      reread.give(new Response(JSON.stringify(SAVED), { status: 200 }))
    })

    expect(await screen.findByText(SAVED_LINE)).toBeInTheDocument()
    expect(status).toHaveTextContent(/^$/)
    expect(screen.queryByRole('button', { name: 'Try again to load your model key' })).not.toBeInTheDocument()
    expect(button('Replace key')).toHaveFocus()
  })

  it('keeps Try again and its focus when the read fails again', async () => {
    const fetchMock = service({ get: () => answerText(500, '{"detail": "down"}') })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    const alert = screen.getByRole('alert')
    expect(await screen.findByText(READ_FAILED)).toBe(alert)

    await user.click(button('Try again to load your model key'))

    await waitFor(() => {
      expect(callsWith(fetchMock, 'GET')).toHaveLength(2)
    })
    await waitFor(() => {
      expectFree('Try again to load your model key')
    })
    expect(alert).toHaveTextContent(READ_FAILED)
    expect(button('Try again to load your model key')).toHaveFocus()
  })

  it('says to sign in when Clerk has no session token, and asks nothing', async () => {
    clerk.getToken.mockResolvedValue(null)
    const fetchMock = service({ get: () => answer(404, NONE) })

    render(<ModelKeyPanel />)

    expect(await screen.findByText('The service did not accept your sign-in. Sign in again.')).toBeInTheDocument()
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('checks a key, then shows it saved, takes the input away and stores nothing itself', async () => {
    const put = later()
    const fetchMock = service({ get: () => answer(404, NONE), put: put.reply })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    const status = screen.getByRole('status')
    const typed = await screen.findByLabelText('Anthropic API key')
    await user.type(typed, KEY)

    await user.click(button('Save key'))

    expect(status).toHaveTextContent(CHECKING)
    expectHeld('Save key')
    expect(typed).toHaveAttribute('readonly')
    const [[, init]] = callsWith(fetchMock, 'PUT')
    expect(JSON.parse(String(init?.body))).toEqual({
      provider: 'anthropic',
      key: KEY,
    })
    expect(new Headers(init?.headers).get('Authorization')).toBe(
      `Bearer ${SESSION_TOKEN}`,
    )

    await act(async () => {
      put.give(new Response(JSON.stringify(NEWLY_SAVED), { status: 200 }))
    })

    expect(await screen.findByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
    expect(status).toHaveTextContent(KEY_SAVED)
    expect(typed).not.toBeInTheDocument()
    expect(button('Replace key')).toHaveFocus() // Save left the page with the form
    expect(localStorage.length).toBe(0)
    expect(sessionStorage.length).toBe(0)
  })

  it('leaves the form closed while the Enter that saved the key is held down', async () => {
    const fetchMock = service({
      get: () => answer(404, NONE),
      put: () => answer(200, NEWLY_SAVED),
    })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    await screen.findByText(NONE_SAVED)
    await user.type(keyInput(), KEY)

    // The answer comes while it is held, since the page has time between two repeats.
    await user.keyboard('{Enter>30/}')

    expect(screen.getByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
    expect(screen.queryByLabelText('Anthropic API key')).not.toBeInTheDocument()
    expect(button('Replace key')).toHaveFocus()
    expect(callsWith(fetchMock, 'PUT')).toHaveLength(1)
  })

  it.each(['Replace key', 'Remove key'])(
    'asks for no key while the Enter that pressed %s is held down',
    async (name) => {
      service({ get: () => answer(200, SAVED), delete: noContent })
      const user = userEvent.setup()
      render(<ModelKeyPanel />)
      await screen.findByText(SAVED_LINE)
      button(name).focus()

      await user.keyboard('{Enter>30/}')

      expect(keyInput()).toHaveFocus()
      expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    },
  )

  it('sends nothing for a second Save, or Remove, while a check runs', async () => {
    const fetchMock = service({ get: () => answer(200, SAVED), put: later().reply })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    await user.click(await screen.findByRole('button', { name: 'Replace key' }))
    await user.type(keyInput(), KEY)
    await user.click(button('Save key'))

    await user.click(button('Save key'))
    await user.type(keyInput(), '{Enter}')
    await user.click(button('Remove key'))

    expectHeld('Save key')
    expectHeld('Remove key')
    expect(callsWith(fetchMock, 'PUT')).toHaveLength(1)
    expect(callsWith(fetchMock, 'DELETE')).toHaveLength(0)
  })

  it.each([
    [
      422,
      'malformed',
      'That does not look like an Anthropic API key. Copy the whole key again, with no spaces, and check that Anthropic is the one chosen.',
    ],
    [422, 'rejected', REJECTED],
    [422, 'not-permitted', 'That key cannot use claude-opus-5-5, the model this app runs.'],
    [
      422,
      'model-not-found',
      'Anthropic did not find claude-opus-5-5, the model this app runs, for that key. Either the key may not use it, or Anthropic no longer offers it. If a second key says the same, it is the service that must change: tell whoever runs it.',
    ],
    [
      503,
      'country-refused',
      'Anthropic does not serve the place this service asks from, so nothing was saved. Your key is not the cause, and waiting will not help: tell whoever runs this service.',
    ],
    [
      503,
      'unavailable',
      "Anthropic did not confirm the key, so nothing was saved. Try again later; if it keeps happening, check the key's limits in the Claude Console.",
    ],
    [
      429,
      'check-running',
      'A check of your key is already running. Wait for it to finish.',
    ],
    [
      429,
      'too-many-checks',
      'You have checked a key 10 times in the last hour, the most allowed. You can check the next in 50 minutes.',
    ],
  ] as const)(
    'shows the backend sentence for a %i %s refusal',
    async (status, reason, detail) => {
      service({
        get: () => answer(404, NONE),
        put: () => answer(status, { detail, reason }),
      })
      const user = userEvent.setup()
      render(<ModelKeyPanel />)
      const alert = screen.getByRole('alert')
      await user.type(await screen.findByLabelText('Anthropic API key'), KEY)

      await user.click(button('Save key'))

      expect(await screen.findByText(detail)).toBe(alert)
      expect(screen.getByText(NONE_SAVED)).toBeInTheDocument()
      expectFree('Save key')
      expect(keyInput()).not.toHaveAttribute('readonly')
      expect(keyInput()).toHaveFocus()
    },
  )

  it.each([
    ['empty', ''],
    ['only spaces', '   '],
  ])('asks for a key when the box is %s, and sends nothing', async (_what, typed) => {
    const fetchMock = service({ get: () => answer(404, NONE) })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    const box = await screen.findByLabelText('Anthropic API key')
    if (typed !== '') {
      await user.type(box, typed)
    }

    await user.click(button('Save key'))

    expect(screen.getByRole('alert').textContent).toBe('Paste a key first.')
    expect(box).toHaveFocus()
    expectFree('Save key')
    expect(callsWith(fetchMock, 'PUT')).toHaveLength(0)
  })

  it('shows the backend sentence when the person’s data was deleted during the save', async () => {
    const detail = 'Your data was deleted while this was on its way, so nothing was saved'
    service({ get: () => answer(404, NONE), put: () => answer(409, { detail }) })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    await user.type(await screen.findByLabelText('Anthropic API key'), KEY)

    await user.click(button('Save key'))

    await waitFor(() => {
      expect(screen.getByRole('alert')).toHaveTextContent(detail)
    })
    expectFree('Save key')
    expect(keyInput()).toHaveFocus()
  })

  it.each([
    ['the service fails', () => answerText(500, '{"detail": "down"}')],
    ['the request fails', () => Promise.reject(new TypeError('Failed to fetch'))],
  ])('says that the key is not saved yet, and not that none is saved, when %s', async (_case, reply) => {
    service({ get: () => answer(404, NONE), put: reply })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    await user.type(await screen.findByLabelText('Anthropic API key'), KEY)

    await user.click(screen.getByRole('button', { name: 'Save key' }))

    expect(await screen.findByText(NOT_SAVED_YET)).toBe(screen.getByRole('alert'))
    expect(screen.queryByText(NONE_SAVED)).not.toBeInTheDocument()
    expectFree('Save key')
    expect(keyInput()).toHaveFocus()
  })

  it('says that the key could not be saved when it was never sent', async () => {
    const fetchMock = service({ get: () => answer(404, NONE) })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    await user.type(await screen.findByLabelText('Anthropic API key'), KEY)
    clerk.getToken.mockRejectedValue(new Error('offline'))

    await user.click(button('Save key'))

    expect(await screen.findByText(SAVE_FAILED)).toBe(screen.getByRole('alert'))
    expect(screen.getByText(NONE_SAVED)).toBeInTheDocument()
    expect(callsWith(fetchMock, 'PUT')).toHaveLength(0)
  })

  it('shows the key that was saved although the answer was lost', async () => {
    const onChange = vi.fn()
    const read = inTurn(() => answer(200, SAVED), () => answer(200, NEWLY_SAVED))
    service({ get: read, put: () => Promise.reject(new TypeError('Failed to fetch')) })
    const user = userEvent.setup()
    render(<ModelKeyPanel onChange={onChange} />)
    await user.click(await screen.findByRole('button', { name: 'Replace key' }))
    await user.type(keyInput(), KEY)

    await user.click(button('Save key'))

    expect(await screen.findByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    expect(screen.getByRole('status')).toHaveTextContent(KEY_SAVED)
    expect(screen.queryByLabelText('Anthropic API key')).not.toBeInTheDocument()
    expect(button('Replace key')).toHaveFocus()
    expect(onChange).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['the key is as it was', () => answer(200, SAVED), NOT_SAVED_YET],
    [
      'the one saved since is another key of the same company',
      () => answer(200, { ...NEWLY_SAVED, last_four: 'mnop' }),
      NOT_SAVED_YET,
    ],
    [
      'the one saved since is another company’s, with the same end',
      () => answer(200, { ...NEWLY_SAVED, provider: 'openai' }),
      NOT_SAVED_YET,
    ],
    // The one saved before was the same key, and its time says that it is no new save.
    [
      'the one shown is the key typed',
      () => answer(200, { ...NEWLY_SAVED, checked_at: SAVED.checked_at }),
      NOT_SAVED_YET,
    ],
    ['the key cannot be read', () => answerText(500, '{"detail": "down"}'), SAVE_UNSURE],
  ])('keeps the key typed after a save with no answer when %s', async (_how, now, sentence) => {
    const onChange = vi.fn()
    service({
      get: inTurn(() => answer(200, SAVED), now),
      put: () => Promise.reject(new TypeError('Failed to fetch')),
    })
    const user = userEvent.setup()
    render(<ModelKeyPanel onChange={onChange} />)
    await user.click(await screen.findByRole('button', { name: 'Replace key' }))
    await user.type(keyInput(), KEY)

    await user.click(button('Save key'))

    expect(await screen.findByText(sentence)).toBe(screen.getByRole('alert'))
    expect(keyInput()).toHaveValue(KEY)
    expect(keyInput()).toHaveFocus()
    expectFree('Save key')
    expect(onChange).not.toHaveBeenCalled()
  })

  it('gives up on a save after thirty seconds without an answer', async () => {
    vi.useFakeTimers()
    service({ get: () => answer(404, NONE) })
    render(<ModelKeyPanel />)
    await act(() => vi.advanceTimersByTimeAsync(0))
    fireEvent.change(keyInput(), { target: { value: KEY } })

    fireEvent.click(screen.getByRole('button', { name: 'Save key' }))
    await act(() => vi.advanceTimersByTimeAsync(29_999))
    expect(screen.getByText(CHECKING)).toBeInTheDocument()
    await act(() => vi.advanceTimersByTimeAsync(1))

    expect(screen.getByText(NOT_SAVED_YET)).toBeInTheDocument()
    expectFree('Save key')
  })

  it('removes the key without asking, says so, then offers the form with focus in it', async () => {
    const removal = later()
    const fetchMock = service({ get: () => answer(200, SAVED), delete: removal.reply })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    const status = screen.getByRole('status')

    await user.click(await screen.findByRole('button', { name: 'Remove key' }))

    expect(status).toHaveTextContent(REMOVING)
    expectHeld('Remove key')
    expectHeld('Replace key')
    await user.click(button('Remove key'))
    await user.click(button('Replace key'))
    expect(screen.queryByLabelText('Anthropic API key')).not.toBeInTheDocument()

    await act(async () => {
      removal.give(new Response(null, { status: 204 }))
    })

    expect(await screen.findByText(NONE_SAVED)).toBeInTheDocument()
    expect(status).toHaveTextContent(REMOVED)
    expect(screen.queryByText(SAVED_LINE)).not.toBeInTheDocument()
    expect(keyInput()).toHaveValue('')
    expect(keyInput()).toHaveFocus()
    expect(callsWith(fetchMock, 'DELETE')).toHaveLength(1)
  })

  it('focuses the input when the replace form opens', async () => {
    service({ get: () => answer(200, SAVED) })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)

    await user.click(await screen.findByRole('button', { name: 'Replace key' }))

    expect(keyInput()).toHaveFocus()
  })

  it('closes the replace form on Cancel, sending nothing and putting focus back on Replace', async () => {
    const fetchMock = service({ get: () => answer(200, SAVED) })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    await user.click(await screen.findByRole('button', { name: 'Replace key' }))
    await user.type(keyInput(), KEY)

    await user.click(button('Cancel'))

    expect(screen.queryByLabelText('Anthropic API key')).not.toBeInTheDocument()
    expect(screen.getByText(SAVED_LINE)).toBeInTheDocument()
    expect(button('Replace key')).toHaveFocus()
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })

  it('offers no Cancel when there is no usable key to go back to', async () => {
    service({ get: () => answer(404, NONE) })
    render(<ModelKeyPanel />)

    await screen.findByText(NONE_SAVED)

    expect(screen.queryByRole('button', { name: 'Cancel' })).not.toBeInTheDocument()
  })

  it('clears a key being typed when the saved one is removed', async () => {
    service({ get: () => answer(200, SAVED), delete: noContent })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    await user.click(await screen.findByRole('button', { name: 'Replace key' }))
    await user.type(keyInput(), KEY)

    await user.click(screen.getByRole('button', { name: 'Remove key' }))

    expect(await screen.findByText(NONE_SAVED)).toBeInTheDocument()
    expect(keyInput()).toHaveValue('')
  })

  it.each([
    ['gone', () => answer(404, NONE), NONE_SAVED, REMOVED, '', 1],
    ['still there', () => answer(200, SAVED), SAVED_LINE, '', REMOVE_FAILED, 0],
    [
      'unreadable',
      () => answerText(500, '{"detail": "down"}'),
      SAVED_LINE,
      '',
      REMOVE_UNSURE,
      0,
    ],
  ])('reads the key after a removal with no answer: it is %s', async (_how, now, shown, status, alert, heard) => {
    const onChange = vi.fn()
    service({
      get: inTurn(() => answer(200, SAVED), now),
      delete: () => Promise.reject(new TypeError('Failed to fetch')),
    })
    const user = userEvent.setup()
    render(<ModelKeyPanel onChange={onChange} />)

    await user.click(await screen.findByRole('button', { name: 'Remove key' }))

    await waitFor(() => {
      expect(screen.getByRole('status').textContent).toBe(status)
    })
    expect(screen.getByRole('alert').textContent).toBe(alert)
    expect(screen.getByText(shown)).toBeInTheDocument()
    expect(onChange).toHaveBeenCalledTimes(heard)
  })

  it('says the key could not be removed when the service fails, and keeps showing it', async () => {
    service({
      get: () => answer(200, SAVED),
      delete: () => answerText(500, '{"detail": "down"}'),
    })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)

    await user.click(await screen.findByRole('button', { name: 'Remove key' }))

    expect(await screen.findByText(REMOVE_FAILED)).toBeInTheDocument()
    expect(screen.getByText(SAVED_LINE)).toBeInTheDocument()
  })

  it('shows why a key is not removed while another is checked, and keeps showing it', async () => {
    const detail = 'A check of a key of yours is still running, so nothing was removed.'
    service({
      get: () => answer(200, SAVED),
      delete: () => answer(409, { detail } satisfies RemovalRefusedBody),
    })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)

    await user.click(await screen.findByRole('button', { name: 'Remove key' }))

    expect(await screen.findByText(detail)).toBeInTheDocument()
    expect(screen.getByRole('status').textContent).toBe('')
    expect(screen.getByText(SAVED_LINE)).toBeInTheDocument()
  })

  describe('when the service refuses to remove the key', () => {
    const ANOTHER_SAVED =
      'Another key has been saved since. Look at which one is saved now before you remove it.'
    const USED_NO_MORE = { ...SAVED, usable: false } satisfies SavedModelKeyBody
    const USED_NO_MORE_LINE =
      'Your saved key ending in abcd can no longer be used. Enter it again.'

    /** The panel after a refused Remove, whose readings answer as `reads` say, the first shown. */
    async function refused(line: string, ...reads: Reply[]) {
      const keyRoute = service({
        get: inTurn(...reads),
        delete: () => answer(409, { detail: ANOTHER_SAVED } satisfies RemovalRefusedBody),
      })
      render(<ModelKeyPanel />)
      await screen.findByText(line)
      await userEvent.setup().click(button('Remove key'))
      await waitFor(() => {
        expect(callsWith(keyRoute, 'GET')).toHaveLength(2)
      })
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 0))
      })
      return keyRoute
    }

    it('names the key on show, then shows the one saved since, with the service’s sentence', async () => {
      const keyRoute = await refused(
        SAVED_LINE,
        () => answer(200, SAVED),
        () => answer(200, NEWLY_SAVED),
      )

      expect(callsWith(keyRoute, 'DELETE').map(([url]) => url)).toEqual([
        '/api/model-key?checked_at=2026-11-07T12%3A00%3A00Z',
      ])
      expect(screen.getByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
      expect(screen.queryByText(SAVED_LINE)).toBeNull()
      expect(screen.getByRole('alert')).toHaveTextContent(ANOTHER_SAVED)
      expect(button('Remove key')).toHaveFocus()
    })

    it('removes no key saved since while the Enter that pressed Remove is held down', async () => {
      const keyRoute = service({
        get: inTurn(
          () => answer(200, SAVED),
          () => answer(200, NEWLY_SAVED),
        ),
        delete: inTurn(
          () => answer(409, { detail: ANOTHER_SAVED } satisfies RemovalRefusedBody),
          noContent,
        ),
      })
      const user = userEvent.setup()
      render(<ModelKeyPanel />)
      await screen.findByText(SAVED_LINE)
      button('Remove key').focus()

      await user.keyboard('{Enter>30/}')

      expect(callsWith(keyRoute, 'DELETE')).toHaveLength(1)
      expect(screen.getByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
      expect(screen.getByRole('alert')).toHaveTextContent(ANOTHER_SAVED)
    })

    it('keeps the sentence until the key has been read, whenever that is', async () => {
      await refused(
        SAVED_LINE,
        () => answer(200, SAVED),
        () => Promise.reject(new TypeError('no network')),
        () => answer(200, NEWLY_SAVED),
        () => answer(200, SAVED),
      )
      expect(screen.getByText(SAVED_LINE)).toBeInTheDocument()

      await comesBack()

      expect(screen.getByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
      expect(screen.getByRole('alert')).toHaveTextContent(ANOTHER_SAVED)
      await comesBack()
      expect(screen.getByText(SAVED_LINE)).toBeInTheDocument()
      expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    })

    it.each([
      ['no form was open', SAVED, SAVED_LINE],
      ['the form was open for a key no longer usable', USED_NO_MORE, USED_NO_MORE_LINE],
    ])('drops the sentence when the key turns out to be gone, where %s', async (_where, first, line) => {
      await refused(line, () => answer(200, first), () => answer(404, NONE))

      expect(screen.getByText(NONE_SAVED)).toBeInTheDocument()
      expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    })
  })

  it('tells the page once a key is saved, and not when a save is refused or fails', async () => {
    const onChange = vi.fn()
    let puts = 0
    service({
      get: () => answer(404, NONE),
      put: () => {
        puts += 1
        return puts === 1
          ? answer(422, { detail: REJECTED, reason: 'rejected' })
          : puts === 2
            ? answerText(500, '{"detail": "down"}')
            : answer(200, NEWLY_SAVED)
      },
    })
    const user = userEvent.setup()
    render(<ModelKeyPanel onChange={onChange} />)
    await user.type(await screen.findByLabelText('Anthropic API key'), KEY)

    await user.click(button('Save key'))
    expect(await screen.findByText(REJECTED)).toBeInTheDocument()
    await user.click(button('Save key'))
    expect(await screen.findByText(NOT_SAVED_YET)).toBeInTheDocument()
    expect(onChange).not.toHaveBeenCalled()
    await user.click(button('Save key'))

    expect(await screen.findByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
    expect(onChange).toHaveBeenCalledTimes(1)
  })

  it('tells the page once a key is removed, and not when a removal fails', async () => {
    const onChange = vi.fn()
    let deletes = 0
    service({
      get: () => answer(200, SAVED),
      delete: () => {
        deletes += 1
        return deletes === 1 ? answerText(500, '{"detail": "down"}') : noContent()
      },
    })
    const user = userEvent.setup()
    render(<ModelKeyPanel onChange={onChange} />)

    await user.click(await screen.findByRole('button', { name: 'Remove key' }))
    expect(await screen.findByText(REMOVE_FAILED)).toBeInTheDocument()
    expect(onChange).not.toHaveBeenCalled()
    await user.click(button('Remove key'))

    expect(await screen.findByText(NONE_SAVED)).toBeInTheDocument()
    expect(onChange).toHaveBeenCalledTimes(1)
  })

  it('reaches the choice, the input and Save by Tab when no key is saved', async () => {
    service({ get: () => answer(404, NONE) })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    await screen.findByText(NONE_SAVED)

    await user.tab()
    expect(choice('Anthropic')).toHaveFocus()
    await user.tab()
    expect(keyInput()).toHaveFocus()
    await user.tab()
    expect(screen.getByRole('button', { name: 'Save key' })).toHaveFocus()
  })

  it('reaches Replace and Remove by Tab when a key is saved', async () => {
    service({ get: () => answer(200, SAVED) })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    await screen.findByText(SAVED_LINE)

    await user.tab()
    expect(screen.getByRole('button', { name: 'Replace key' })).toHaveFocus()
    await user.tab()
    expect(screen.getByRole('button', { name: 'Remove key' })).toHaveFocus()
  })

  describe('the choice of a provider', () => {
    const GOOGLE_SAVED = { ...SAVED, provider: 'google' } satisfies SavedModelKeyBody

    it('offers the three by name and estimated cost, the first chosen, and says what was not measured', async () => {
      service({ get: () => answer(404, NONE) })
      render(<ModelKeyPanel />)

      const group = await screen.findByRole('group', { name: 'Which company’s model to use' })

      const choices = within(group).getAllByRole<HTMLInputElement>('radio')
      expect(choices.map((one) => one.labels?.[0].textContent?.trim())).toEqual([
        'Anthropic, about $3.50 to rate 100 postings',
        'OpenAI, about $1.50 to rate 100 postings',
        'Google, about $2.50 to rate 100 postings',
      ])
      expect(choices.map((one) => one.checked)).toEqual([true, false, false])
      expect(group).toHaveAccessibleDescription(
        'How well the ratings fit has not been measured with any of them, so this is a choice about cost and about which company you have an account with. The costs are estimates.',
      )
    })

    it('sends the key to the one chosen, and keeps what was typed when the choice changes', async () => {
      const put = later()
      const fetchMock = service({ get: () => answer(404, NONE), put: put.reply })
      const user = userEvent.setup()
      render(<ModelKeyPanel />)
      await user.type(await screen.findByLabelText('Anthropic API key'), KEY)

      await user.click(choice('OpenAI'))

      expect(screen.queryByLabelText('Anthropic API key')).not.toBeInTheDocument()
      expect(keyInput('OpenAI')).toHaveValue(KEY)
      expect(within(guide()).getByRole('link', { name: 'OpenAI Platform' })).toBeInTheDocument()
      expect(screen.getByText(DAILY_LIMIT.replace('Anthropic', 'OpenAI'))).toBeInTheDocument()

      await user.click(button('Save key'))
      expect(screen.getByRole('status')).toHaveTextContent('Checking the key with OpenAI…')
      const [[, init]] = callsWith(fetchMock, 'PUT')
      expect(JSON.parse(String(init?.body))).toEqual({ provider: 'openai', key: KEY })

      await act(async () => {
        put.give(new Response(JSON.stringify({ ...NEWLY_SAVED, provider: 'openai' })))
      })
      expect(
        await screen.findByText('OpenAI key ending in wxyz, checked Nov 8, 2026'),
      ).toBeInTheDocument()
    })

    it('keeps the choice while a key is checked', async () => {
      service({ get: () => answer(404, NONE), put: later().reply })
      const user = userEvent.setup()
      render(<ModelKeyPanel />)
      await user.type(await screen.findByLabelText('Anthropic API key'), KEY)
      await user.click(button('Save key'))

      await user.click(choice('Google'))

      expect(choice('Anthropic')).toBeChecked()
      for (const name of ['Anthropic', 'OpenAI', 'Google']) {
        expect(choice(name)).toHaveAttribute('aria-disabled', 'true')
      }
      expect(screen.getByRole('status')).toHaveTextContent(CHECKING)
    })

    it('starts on the saved key’s own, and goes back to it on Cancel', async () => {
      service({ get: () => answer(200, GOOGLE_SAVED) })
      const user = userEvent.setup()
      render(<ModelKeyPanel />)
      expect(
        await screen.findByText('Google key ending in abcd, checked Nov 7, 2026'),
      ).toBeInTheDocument()
      expect(screen.getByText(DAILY_LIMIT.replace('Anthropic', 'Google'))).toBeInTheDocument()

      await user.click(button('Replace key'))
      expect(choice('Google')).toBeChecked()
      expect(keyInput('Google')).toHaveFocus()
      await user.click(choice('OpenAI'))
      // The saved key is still the one that is billed.
      expect(screen.getByText(DAILY_LIMIT.replace('Anthropic', 'Google'))).toBeInTheDocument()
      await user.click(button('Cancel'))
      await user.click(button('Replace key'))

      expect(choice('Google')).toBeChecked()
    })

    it('says before Save that a new key replaces the saved one, which goes on working', async () => {
      service({ get: () => answer(200, GOOGLE_SAVED) })
      const user = userEvent.setup()
      render(<ModelKeyPanel />)
      await user.click(await screen.findByRole('button', { name: 'Replace key' }))

      await user.click(choice('Anthropic'))

      const said =
        'The key you save here replaces the one saved now. If you stop using that one, turn it off on Google’s credentials page: it goes on working until you do.'
      expect(keyInput()).toHaveAccessibleDescription(said)
      const link = screen.getByRole('link', { name: 'credentials page' })
      expect(link).toHaveAttribute('href', GOOGLE.turn_off_page.address)
      expect(
        link.compareDocumentPosition(button('Save key')) & Node.DOCUMENT_POSITION_FOLLOWING,
      ).toBeTruthy()
    })

    it('says nothing of replacing when no key is saved', async () => {
      service({ get: () => answer(404, NONE) })
      render(<ModelKeyPanel />)

      expect(await screen.findByLabelText('Anthropic API key')).not.toHaveAccessibleDescription()
    })

    it('says beside a key of Google’s, and of no other, that it cannot see whether billing is set up', async () => {
      const said = /^This app cannot see whether the project of this key has billing set up\./
      service({ get: () => answer(200, GOOGLE_SAVED) })
      const { unmount } = render(<ModelKeyPanel />)
      expect(await screen.findByText(said)).toBeInTheDocument()
      unmount()

      service({ get: () => answer(200, SAVED) })
      render(<ModelKeyPanel />)
      expect(await screen.findByText(SAVED_LINE)).toBeInTheDocument()
      expect(screen.queryByText(said)).not.toBeInTheDocument()
    })

    it('points from a key of Google’s to the step on billing only while the steps are Google’s', async () => {
      const step = /see step 2 of How to get a key, below/
      service({ get: () => answer(200, GOOGLE_SAVED) })
      const user = userEvent.setup()
      render(<ModelKeyPanel />)
      expect(await screen.findByText(step)).toBeInTheDocument()

      await user.click(button('Replace key'))
      await user.click(choice('OpenAI'))

      expect(screen.queryByText(step)).toBeNull()
      expect(screen.getByText(/Without billing Google refuses what this app asks\.$/)).toBeInTheDocument()
      await user.click(choice('Google'))
      expect(screen.getByText(step)).toBeInTheDocument()
    })

    it('says whose key stopped working', async () => {
      service({
        get: () =>
          answer(200, {
            ...SAVED,
            provider: 'openai',
            failure: 'rejected',
            failed_at: '2026-11-09T12:00:00Z',
          }),
      })
      render(<ModelKeyPanel />)

      expect(
        await screen.findByText(
          'OpenAI stopped accepting this key. Nothing more is asked of a model until you save a new one.',
        ),
      ).toBeInTheDocument()
      expect(
        screen.getByText('OpenAI key ending in abcd, stopped working Nov 9, 2026'),
      ).toBeInTheDocument()
    })

    it('says of a key that may not use the model what its provider may mean by it, in the service’s words', async () => {
      service({
        get: () =>
          answer(200, {
            ...GOOGLE_SAVED,
            failure: 'not-permitted',
            failed_at: '2026-11-09T12:00:00Z',
          }),
      })
      render(<ModelKeyPanel />)

      expect(
        await screen.findByText(
          `This key can no longer use Gemini Neon, the model this app runs. ${GOOGLE.not_permitted_advice} Nothing more is asked of a model until you save a key again.`,
        ),
      ).toBeInTheDocument()
    })

    it('says how many postings a day are rated by the service’s own number', async () => {
      service({
        get: () => answer(404, NONE),
        offered: () => providersAnswer({ ...OFFERED, ratings_a_day: 40 }),
      })
      render(<ModelKeyPanel />)

      expect(await screen.findByText(DAILY_LIMIT.replace('100', '40'))).toBeInTheDocument()
    })

    it('offers no form until it knows what is offered, and reads both again on Try again', async () => {
      let reads = 0
      service({
        get: () => answer(200, SAVED),
        offered: () => {
          reads += 1
          return reads === 1 ? answerText(500, '{"detail": "down"}') : providersAnswer()
        },
      })
      const user = userEvent.setup()
      render(<ModelKeyPanel />)
      expect(await screen.findByText(READ_FAILED)).toBeInTheDocument()
      expect(screen.queryByRole('radio')).not.toBeInTheDocument()

      await user.click(button('Try again to load your model key'))

      expect(await screen.findByText(SAVED_LINE)).toBeInTheDocument()
      expect(button('Replace key')).toHaveFocus()
    })

    it('tells the page whose key is saved, as it is read, replaced and removed', async () => {
      const heard: (ModelProvider | null)[] = []
      const onProvider = vi.fn((provider: ModelProvider | null) => heard.push(provider))
      service({
        get: () => answer(200, GOOGLE_SAVED),
        put: () => answer(200, { ...NEWLY_SAVED, provider: 'openai' }),
        delete: noContent,
      })
      const user = userEvent.setup()
      render(<ModelKeyPanel onProvider={onProvider} />)
      await user.click(await screen.findByRole('button', { name: 'Replace key' }))
      await user.click(choice('OpenAI'))
      await user.type(keyInput('OpenAI'), KEY)
      await user.click(button('Save key'))
      await screen.findByText(/^OpenAI key ending in wxyz/)
      await user.click(button('Remove key'))
      await screen.findByText(NONE_SAVED)

      expect(heard).toEqual([null, GOOGLE, OPENAI, null])
      // The next key is likely one of the same company.
      expect(choice('OpenAI')).toBeChecked()
    })
  })

  it('opens the steps to a key once it finds that none is saved', async () => {
    const read = later()
    service({ get: read.reply })
    render(<ModelKeyPanel />)
    await waitFor(() => {
      expect(fetch).toHaveBeenCalledTimes(2)
    })
    expect(screen.queryByText('How to get a key')).not.toBeInTheDocument()

    read.give(await answer(404, NONE))

    expect(await screen.findByText(NONE_SAVED)).toBeInTheDocument()
    expect(guide()).toHaveAttribute('open')
    expect(document.body).toHaveFocus()
  })

  it.each([
    ['this service can no longer open', { usable: false }],
    ['Anthropic rejected', { failure: 'rejected', failed_at: '2026-11-09T12:00:00Z' }],
    ['is not permitted', { failure: 'not-permitted', failed_at: '2026-11-09T12:00:00Z' }],
    ['has no credit left', { failure: 'no-credit', failed_at: '2026-11-09T12:00:00Z' }],
  ] as const)(
    'opens the steps when the saved key is one that %s, since scoring waits for a key',
    async (_why, stopped) => {
      service({ get: () => answer(200, { ...SAVED, ...stopped }) })

      render(<ModelKeyPanel />)

      expect(await screen.findByText(/key ending in abcd/)).toBeInTheDocument()
      expect(guide()).toHaveAttribute('open')
      expect(document.body).toHaveFocus()
    },
  )

  it('keeps the steps folded with a working key saved, and opens and folds them when asked', async () => {
    service({ get: () => answer(200, SAVED) })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    await screen.findByText(SAVED_LINE)
    expect(guide()).not.toHaveAttribute('open')

    await user.click(guideLine())
    expect(guide()).toHaveAttribute('open')

    await user.click(guideLine())
    expect(guide()).not.toHaveAttribute('open')
  })

  it('folds the steps once a key is saved, and opens them again once it is removed', async () => {
    service({
      get: () => answer(404, NONE),
      put: () => answer(200, NEWLY_SAVED),
      delete: noContent,
    })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    await screen.findByText(NONE_SAVED)

    await user.type(keyInput(), KEY)
    await user.click(button('Save key'))
    expect(await screen.findByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
    expect(guide()).not.toHaveAttribute('open')
    expect(button('Replace key')).toHaveFocus()

    await user.click(button('Remove key'))
    expect(await screen.findByText(REMOVED)).toBeInTheDocument()
    expect(guide()).toHaveAttribute('open')
    expect(keyInput()).toHaveFocus()
  })

  it('leaves the steps as the person set them when a save is refused', async () => {
    service({
      get: () => answer(404, NONE),
      put: () => Promise.reject(new TypeError('no network')),
    })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    await screen.findByText(NONE_SAVED)
    await user.click(guideLine())

    await user.type(keyInput(), KEY)
    await user.click(button('Save key'))

    expect(await screen.findByText(NOT_SAVED_YET)).toBeInTheDocument()
    expect(guide()).not.toHaveAttribute('open')
  })

  it('leaves the steps open, and focus in them, when it reads the key again and finds one', async () => {
    const again = later()
    let reads = 0
    service({
      get: () => {
        reads += 1
        return reads === 1 ? Promise.reject(new TypeError('no network')) : again.reply()
      },
    })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    await screen.findByText(READ_FAILED)
    await user.click(guideLine())
    const steps = guide()
    await user.click(button('Try again to load your model key'))
    const link = within(guide()).getByRole('link', { name: 'Billing page' })
    link.focus()

    again.give(await answer(200, SAVED))

    expect(await screen.findByText(SAVED_LINE)).toBeInTheDocument()
    expect(guide()).toBe(steps)
    expect(guide()).toHaveAttribute('open')
    expect(link).toHaveFocus()
  })

  describe('when a run has failed on the key', () => {
    const FAILED = {
      ...SAVED,
      failure: 'rejected',
      failed_at: '2026-11-09T12:00:00Z',
    } satisfies SavedModelKeyBody

    /** The panel with a working key on it, whose next reading answers as `next` says. */
    async function shown(next: Reply, replies: Omit<KeyReplies, 'get'> = {}) {
      let reads = 0
      const keyRoute = service({
        ...replies,
        get: () => {
          reads += 1
          return reads === 1 ? answer(200, SAVED) : next()
        },
      })
      const told = {
        onChange: vi.fn<() => void>(),
        onProvider: vi.fn<(provider: ModelProvider | null) => void>(),
      }
      const { rerender } = render(<ModelKeyPanel failures={0} {...told} />)
      await screen.findByText(SAVED_LINE)
      const fails = (failures = 1) => {
        rerender(<ModelKeyPanel failures={failures} {...told} />)
      }
      return { keyRoute, ...told, fails }
    }

    it('keeps the key being typed, whose it is, and focus on it', async () => {
      const { onChange, fails } = await shown(() => answer(200, FAILED))
      const user = userEvent.setup()
      await user.click(button('Replace key'))
      await user.click(choice('OpenAI'))
      await user.type(keyInput('OpenAI'), 'sk-half-typed')

      fails()

      expect(await screen.findByText(STOPPED_LINE)).toBeInTheDocument()
      expect(choice('OpenAI')).toBeChecked()
      expect(keyInput('OpenAI')).toHaveValue('sk-half-typed')
      expect(keyInput('OpenAI')).toHaveFocus()
      expect(onChange).toHaveBeenCalledTimes(1)
    })

    it('keeps the company chosen while the reading is out', async () => {
      const again = later()
      const { fails } = await shown(again.reply)
      const user = userEvent.setup()
      fails()
      await user.click(button('Replace key'))
      await user.click(choice('OpenAI'))

      again.give(await answer(200, FAILED))

      expect(await screen.findByText(STOPPED_LINE)).toBeInTheDocument()
      expect(choice('OpenAI')).toBeChecked()
    })

    it.each(['Replace key', 'Remove key'])('leaves focus on %s', async (name) => {
      const { fails } = await shown(() => answer(200, FAILED))
      const focused = button(name)
      focused.focus()

      fails()

      expect(await screen.findByText(STOPPED_LINE)).toBeInTheDocument()
      expect(focused).toHaveFocus()
    })

    it.each([true, false])('leaves the steps to a key as they were, open: %s', async (open) => {
      const { fails } = await shown(() => answer(200, FAILED))
      if (open) {
        await userEvent.setup().click(guideLine())
      }
      const steps = guide()

      fails()

      expect(await screen.findByText(STOPPED_LINE)).toBeInTheDocument()
      expect(guide()).toBe(steps)
      expect(guide().hasAttribute('open')).toBe(open)
    })

    it.each<[string, Reply]>([
      ['does not come', () => Promise.reject(new TypeError('no network'))],
      ['is a failure', () => answerText(500, 'down')],
    ])('leaves the panel as it was when the reading %s', async (_how, next) => {
      const { keyRoute, onChange, fails } = await shown(next)

      fails()

      await waitFor(() => {
        expect(callsWith(keyRoute, 'GET')).toHaveLength(2)
      })
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 0))
      })
      expect(screen.getByText(SAVED_LINE)).toBeInTheDocument()
      expect(button('Replace key')).toBeInTheDocument()
      expect(screen.getByRole('alert')).toBeEmptyDOMElement()
      expect(screen.getByRole('status')).toBeEmptyDOMElement()
      expect(onChange).not.toHaveBeenCalled()
    })

    it.each(['Replace key', 'Remove key'])(
      'says that no key is saved when the reading finds none, and moves focus from %s to the form',
      async (name) => {
        const { keyRoute, onChange, onProvider, fails } = await shown(() => answer(404, NONE))
        button(name).focus()

        fails()

        expect(await screen.findByText(NONE_SAVED)).toBeInTheDocument()
        expect(screen.queryByText(SAVED_LINE)).toBeNull()
        expect(keyInput()).toHaveFocus()
        expect(guide()).not.toHaveAttribute('open')
        expect(screen.getByRole('alert')).toBeEmptyDOMElement()
        expect(onChange).toHaveBeenCalledTimes(1)
        expect(onProvider).toHaveBeenLastCalledWith(null)
        expect(callsWith(keyRoute, 'GET')).toHaveLength(2)
      },
    )

    it('leaves the form as it is when the reading finds no key, and says so once it is cancelled', async () => {
      const { keyRoute, onChange, fails } = await shown(() => answer(404, NONE))
      const user = userEvent.setup()
      await user.click(button('Replace key'))
      await user.click(choice('OpenAI'))
      await user.type(keyInput('OpenAI'), 'sk-half-typed')

      fails()
      await waitFor(() => {
        expect(callsWith(keyRoute, 'GET')).toHaveLength(2)
      })
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 0))
      })

      expect(choice('OpenAI')).toBeChecked()
      expect(keyInput('OpenAI')).toHaveValue('sk-half-typed')
      expect(keyInput('OpenAI')).toHaveFocus()
      expect(button('Cancel')).toBeInTheDocument()
      expect(onChange).not.toHaveBeenCalled()

      await user.click(button('Cancel'))

      expect(await screen.findByText(NONE_SAVED)).toBeInTheDocument()
      expect(onChange).toHaveBeenCalledTimes(1)
      expect(keyInput()).toHaveFocus()
    })

    it('opens the form on the company of the key that the reading found', async () => {
      const { onProvider, fails } = await shown(() =>
        answer(200, { ...FAILED, provider: 'openai', last_four: 'efgh' }),
      )

      fails()

      const stopped = 'OpenAI key ending in efgh, stopped working Nov 9, 2026'
      expect(await screen.findByText(stopped)).toBeInTheDocument()
      expect(onProvider).toHaveBeenLastCalledWith(OPENAI)
      await userEvent.setup().click(button('Replace key'))
      expect(choice('OpenAI')).toBeChecked()
      expect(keyInput('OpenAI')).toBeInTheDocument()
    })

    it('shows the key just saved, not the one that a reading found before it', async () => {
      const again = later()
      const check = later()
      let reads = 0
      const { fails } = await shown(
        () => {
          reads += 1
          return reads === 1 ? again.reply() : answer(200, NEWLY_SAVED)
        },
        { put: check.reply },
      )
      const user = userEvent.setup()
      fails()
      await user.click(button('Replace key'))
      await user.type(keyInput(), KEY)
      await user.click(button('Save key'))
      check.give(await answer(200, NEWLY_SAVED))
      expect(await screen.findByText(NEWLY_SAVED_LINE)).toBeInTheDocument()

      await act(async () => {
        again.give(await answer(200, FAILED))
        await new Promise((resolve) => setTimeout(resolve, 0))
      })

      expect(screen.getByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
      expect(screen.queryByText(STOPPED_LINE)).toBeNull()
    })

    it('reads the saved key once a new one being checked is refused, and keeps the refusal', async () => {
      const check = later()
      const { fails, keyRoute } = await shown(() => answer(200, FAILED), { put: check.reply })
      const user = userEvent.setup()
      await user.click(button('Replace key'))
      await user.type(keyInput(), KEY)
      await user.click(button('Save key'))
      fails()
      await act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 0))
      })
      expect(callsWith(keyRoute, 'GET')).toHaveLength(1)

      check.give(await answer(422, { detail: REJECTED }))

      expect(await screen.findByText(STOPPED_LINE)).toBeInTheDocument()
      expect(screen.getByRole('alert')).toHaveTextContent(REJECTED)
      expect(keyInput()).toHaveValue(KEY)
      expect(keyInput()).toHaveFocus()
    })

    it('reads the key once for each failure, and not again when the form opens', async () => {
      const { keyRoute, fails } = await shown(() => answer(200, FAILED))
      fails()
      await screen.findByText(STOPPED_LINE)

      await userEvent.setup().click(button('Replace key'))
      expect(callsWith(keyRoute, 'GET')).toHaveLength(2)
      fails(2)

      await waitFor(() => {
        expect(callsWith(keyRoute, 'GET')).toHaveLength(3)
      })
    })
  })

  describe('when the page comes back into view', () => {
    const STOPPED = {
      ...SAVED,
      failure: 'rejected',
      failed_at: '2026-11-09T12:00:00Z',
    } satisfies SavedModelKeyBody

    /** The panel once it shows `first`, whose later readings answer as `next` says. */
    async function shown(first: Reply, line: string, next: Reply, replies: Omit<KeyReplies, 'get'> = {}) {
      const keyRoute = service({ ...replies, get: inTurn(first, next) })
      const onChange = vi.fn<() => void>()
      render(<ModelKeyPanel onChange={onChange} />)
      await screen.findByText(line)
      return { keyRoute, onChange }
    }

    it('shows the key that was saved elsewhere in the place of the one it showed', async () => {
      const { onChange } = await shown(
        () => answer(200, SAVED),
        SAVED_LINE,
        () => answer(200, NEWLY_SAVED),
      )

      await comesBack()

      expect(screen.getByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
      expect(screen.queryByText(SAVED_LINE)).toBeNull()
      // The interview is missing no more and no less than it was.
      expect(onChange).not.toHaveBeenCalled()
    })

    it('says no more that a key stopped working once another is saved elsewhere', async () => {
      const { onChange } = await shown(
        () => answer(200, STOPPED),
        STOPPED_LINE,
        () => answer(200, NEWLY_SAVED),
      )
      expect(screen.getByText(/stopped accepting this key/)).toBeInTheDocument()

      await comesBack()

      expect(screen.getByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
      expect(screen.queryByText(/stopped accepting this key/)).toBeNull()
      expect(onChange).toHaveBeenCalledTimes(1)
    })

    it('says that the key stopped working while the page was away', async () => {
      const { onChange } = await shown(
        () => answer(200, SAVED),
        SAVED_LINE,
        () => answer(200, STOPPED),
      )

      await comesBack()

      expect(screen.getByText(STOPPED_LINE)).toBeInTheDocument()
      expect(onChange).toHaveBeenCalledTimes(1)
    })

    it('says that no key is saved once it was removed elsewhere', async () => {
      const { onChange } = await shown(
        () => answer(200, SAVED),
        SAVED_LINE,
        () => answer(404, NONE),
      )

      await comesBack()

      expect(screen.getByText(NONE_SAVED)).toBeInTheDocument()
      expect(screen.queryByText(SAVED_LINE)).toBeNull()
      expect(onChange).toHaveBeenCalledTimes(1)
    })

    it('shows a key saved elsewhere where it said that none was, on the form of its company', async () => {
      const { onChange } = await shown(
        () => answer(404, NONE),
        NONE_SAVED,
        () => answer(200, { ...NEWLY_SAVED, provider: 'openai' }),
      )

      await comesBack()

      expect(screen.getByText('OpenAI key ending in wxyz, checked Nov 8, 2026')).toBeInTheDocument()
      expect(screen.queryByText(NONE_SAVED)).toBeNull()
      expect(screen.queryByLabelText(/API key$/)).toBeNull()
      expect(onChange).toHaveBeenCalledTimes(1)
      await userEvent.setup().click(button('Replace key'))
      expect(choice('OpenAI')).toBeChecked()
    })

    it.each<[string, Reply, string]>([
      ['no key was saved', () => answer(404, NONE), NONE_SAVED],
      ['a key had stopped being usable', () => answer(200, { ...SAVED, usable: false }), 'Your saved key ending in abcd can no longer be used. Enter it again.'],
    ])('keeps a key being typed, whose it is and focus on it, where %s and one now is', async (_was, first, line) => {
      await shown(first, line, () => answer(200, NEWLY_SAVED))
      const user = userEvent.setup()
      await user.click(choice('OpenAI'))
      await user.type(keyInput('OpenAI'), 'sk-half-typed')

      await comesBack()

      expect(screen.getByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
      expect(choice('OpenAI')).toBeChecked()
      expect(keyInput('OpenAI')).toHaveValue('sk-half-typed')
      expect(keyInput('OpenAI')).toHaveFocus()
      await user.click(button('Cancel'))
      expect(button('Replace key')).toHaveFocus()
    })

    it('keeps a key half typed though focus has left the form', async () => {
      await shown(() => answer(404, NONE), NONE_SAVED, () => answer(200, NEWLY_SAVED))
      await userEvent.setup().type(keyInput(), 'sk-half-typed')
      act(() => {
        keyInput().blur()
      })

      await comesBack()

      expect(screen.getByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
      expect(keyInput()).toHaveValue('sk-half-typed')
    })

    it('keeps the form while focus is in it, though nothing is typed yet', async () => {
      await shown(() => answer(404, NONE), NONE_SAVED, () => answer(200, NEWLY_SAVED))
      const input = keyInput()
      act(() => {
        input.focus()
      })

      await comesBack()

      expect(screen.getByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
      expect(keyInput()).toBe(input)
      expect(input).toHaveFocus()
    })

    it('shows the key it could not tell of at first, and closes the form it was typed in', async () => {
      let reads = 0
      service({
        put: () => Promise.reject(new TypeError('no network')),
        get: () => {
          reads += 1
          return reads < 3 ? answer(404, NONE) : answer(200, NEWLY_SAVED)
        },
      })
      const user = userEvent.setup()
      render(<ModelKeyPanel />)
      await screen.findByText(NONE_SAVED)
      await user.type(keyInput(), KEY)
      await user.click(button('Save key'))
      expect(await screen.findByText(NOT_SAVED_YET)).toBeInTheDocument()

      await comesBack()

      expect(screen.getByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
      expect(screen.getByRole('alert')).toBeEmptyDOMElement()
      expect(screen.getByRole('status')).toHaveTextContent(KEY_SAVED)
      expect(screen.queryByLabelText(/API key$/)).toBeNull()
      expect(button('Replace key')).toHaveFocus()
    })

    it('asks no more for a key to be pasted once the form for it has gone', async () => {
      await shown(() => answer(404, NONE), NONE_SAVED, () => answer(200, NEWLY_SAVED))
      await userEvent.setup().click(button('Save key'))
      expect(screen.getByRole('alert')).toHaveTextContent('Paste a key first.')
      act(() => {
        keyInput().blur()
      })

      await comesBack()

      expect(screen.getByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
      expect(screen.queryByLabelText(/API key$/)).toBeNull()
      expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    })

    it('says no more that a key was removed once another is saved elsewhere', async () => {
      await shown(
        () => answer(200, SAVED),
        SAVED_LINE,
        () => answer(200, NEWLY_SAVED),
        { delete: noContent },
      )
      await userEvent.setup().click(button('Remove key'))
      expect(await screen.findByText(REMOVED)).toBeInTheDocument()
      guideLine().focus()

      await comesBack()

      expect(screen.getByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
      expect(screen.getByRole('status')).toBeEmptyDOMElement()
    })

    it.each<[string, Reply]>([
      [
        'was being checked',
        () => answer(409, { detail: 'A check is running.' } satisfies RemovalRefusedBody),
      ],
      ['could not be removed', () => answerText(500, 'down')],
    ])('says no more that a key %s once none is saved', async (_why, removal) => {
      // The refusal is followed by a reading of its own, and the failure is not.
      let removedElsewhere = false
      service({
        get: () => (removedElsewhere ? answer(404, NONE) : answer(200, SAVED)),
        delete: removal,
      })
      render(<ModelKeyPanel />)
      await screen.findByText(SAVED_LINE)
      await userEvent.setup().click(button('Remove key'))
      await waitFor(() => {
        expect(screen.getByRole('alert')).not.toBeEmptyDOMElement()
      })
      await comesBack()
      expect(screen.getByRole('alert')).not.toBeEmptyDOMElement()

      removedElsewhere = true
      await comesBack()

      expect(screen.getByText(NONE_SAVED)).toBeInTheDocument()
      expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    })

    it('goes on saying what is wrong in a form that was open, once none is saved', async () => {
      const line = 'Your saved key ending in abcd can no longer be used. Enter it again.'
      await shown(
        () => answer(200, { ...SAVED, usable: false }),
        line,
        () => answer(404, NONE),
      )
      await userEvent.setup().click(button('Save key'))

      await comesBack()

      expect(screen.getByText(NONE_SAVED)).toBeInTheDocument()
      expect(screen.getByRole('alert')).toHaveTextContent('Paste a key first.')
      expect(keyInput()).toHaveFocus()
    })

    it('moves focus to the form from the page of a key that is saved no more', async () => {
      await shown(
        () => answer(200, { ...SAVED, usable: false }),
        'Your saved key ending in abcd can no longer be used. Enter it again.',
        () => answer(404, NONE),
      )
      const form = keyInput().closest('form')
      within(form ?? document.body).getByRole('link').focus()

      await comesBack()

      expect(screen.getByText(NONE_SAVED)).toBeInTheDocument()
      expect(keyInput()).toHaveFocus()
    })

    it('takes no focus from elsewhere on the page when no key is saved any more', async () => {
      await shown(() => answer(200, SAVED), SAVED_LINE, () => answer(404, NONE))
      guideLine().focus()

      await comesBack()

      expect(screen.getByText(NONE_SAVED)).toBeInTheDocument()
      expect(guideLine()).toHaveFocus()
    })

    it('has nothing wrong left to say of a form that was closed before none was saved', async () => {
      let reads = 0
      service({
        get: () => {
          reads += 1
          return reads === 1 ? answer(200, SAVED) : answer(404, NONE)
        },
      })
      const user = userEvent.setup()
      render(<ModelKeyPanel />)
      await screen.findByText(SAVED_LINE)
      await user.click(button('Replace key'))
      await user.click(button('Save key'))
      expect(screen.getByRole('alert')).toHaveTextContent('Paste a key first.')
      await comesBack()

      await user.click(button('Cancel'))

      expect(await screen.findByText(NONE_SAVED)).toBeInTheDocument()
      expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    })

    it.each<[string, Reply]>([
      ['does not come', () => Promise.reject(new TypeError('no network'))],
      ['is a failure', () => answerText(500, 'down')],
    ])('leaves the panel as it was when the reading %s', async (_how, next) => {
      const { keyRoute, onChange } = await shown(() => answer(200, SAVED), SAVED_LINE, next)

      await comesBack()

      expect(callsWith(keyRoute, 'GET')).toHaveLength(2)
      expect(screen.getByText(SAVED_LINE)).toBeInTheDocument()
      expect(screen.getByRole('alert')).toBeEmptyDOMElement()
      expect(screen.getByRole('status')).toBeEmptyDOMElement()
      expect(onChange).not.toHaveBeenCalled()
    })

    describe('and the reading has no answer', () => {
      async function pass(milliseconds: number): Promise<void> {
        await act(() => vi.advanceTimersByTimeAsync(milliseconds))
      }

      function showPage(state: DocumentVisibilityState): void {
        vi.spyOn(document, 'visibilityState', 'get').mockReturnValue(state)
        act(() => {
          document.dispatchEvent(new Event('visibilitychange'))
        })
      }

      /** The panel with the first key on it, once a reading on return has failed. */
      async function unread(...next: Reply[]) {
        vi.useFakeTimers()
        const down = () => answerText(500, 'down')
        const keyRoute = service({ get: inTurn(() => answer(200, SAVED), down, ...next) })
        render(<ModelKeyPanel />)
        await pass(0)
        showPage('visible')
        await pass(0)
        expect(callsWith(keyRoute, 'GET')).toHaveLength(2)
        return { reads: () => callsWith(keyRoute, 'GET').length }
      }

      it('reads it again each minute until one has, and says nothing meanwhile', async () => {
        const { reads } = await unread(
          () => answerText(500, 'down'),
          () => answer(200, NEWLY_SAVED),
        )

        await pass(59_999)
        expect(reads()).toBe(2)
        await pass(1)
        expect(reads()).toBe(3)
        expect(screen.getByText(SAVED_LINE)).toBeInTheDocument()
        expect(screen.getByRole('alert')).toBeEmptyDOMElement()
        expect(screen.getByRole('status')).toBeEmptyDOMElement()

        await pass(60_000)
        expect(screen.getByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
        await pass(300_000)
        expect(reads()).toBe(4)
      })

      it('leaves the key unread while the page is hidden, and reads it once as it shows again', async () => {
        const { reads } = await unread(() => answer(200, NEWLY_SAVED))

        showPage('hidden')
        await pass(300_000)
        expect(reads()).toBe(2)
        showPage('visible')
        await pass(0)

        expect(reads()).toBe(3)
        expect(screen.getByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
      })

      it('waits no more once a return has it read before the minute is over', async () => {
        const { reads } = await unread(() => answer(200, NEWLY_SAVED))

        await pass(30_000)
        showPage('visible')
        await pass(0)
        expect(reads()).toBe(3)
        await pass(300_000)

        expect(reads()).toBe(3)
      })

      it.each([
        ['for the person to sign in again when that is why', () => answerText(401, '{"detail": "sign in"}')],
        ['for the page to be loaded again when it cannot read the answer', () => answerText(200, '{"provider": "other"}')],
      ])('waits %s', async (_what, reply) => {
        const { reads } = await unread(reply)

        await pass(60_000)
        expect(reads()).toBe(3)
        await pass(300_000)

        expect(reads()).toBe(3)
      })
    })
  })

  it('lets a save out finish when Clerk hands the panel a new token function', async () => {
    const check = later()
    const keyRoute = service({ get: () => answer(404, NONE), put: check.reply })
    const user = userEvent.setup()
    const { rerender } = render(<ModelKeyPanel />)
    await screen.findByText(NONE_SAVED)
    await user.type(keyInput(), KEY)
    await user.click(button('Save key'))
    const first = clerk.getToken
    clerk.getToken = vi.fn<() => Promise<string | null>>().mockResolvedValue(SESSION_TOKEN)
    try {
      rerender(<ModelKeyPanel />)

      check.give(await answer(200, NEWLY_SAVED))

      expect(await screen.findByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
      expect(callsWith(keyRoute, 'GET')).toHaveLength(1)
    } finally {
      clerk.getToken = first
    }
  })

  it('leaves the steps open, and focus in them, when a key is saved while they are read', async () => {
    const check = later()
    service({ get: () => answer(404, NONE), put: check.reply })
    const user = userEvent.setup()
    render(<ModelKeyPanel />)
    await screen.findByText(NONE_SAVED)
    await user.type(keyInput(), KEY)
    await user.click(button('Save key'))
    const link = within(guide()).getByRole('link', { name: 'Billing page' })
    link.focus()

    check.give(await answer(200, NEWLY_SAVED))

    expect(await screen.findByText(NEWLY_SAVED_LINE)).toBeInTheDocument()
    expect(guide()).toHaveAttribute('open')
    expect(link).toHaveFocus()
  })
})

describe('Account', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('shows the model key panel to a signed-in person only', () => {
    service({})
    clerk.signedIn = true
    const { unmount } = render(<Account />)
    expect(screen.getByRole('region', { name: 'Model key' })).toBeInTheDocument()
    unmount()

    clerk.signedIn = false
    render(<Account />)
    expect(screen.queryByRole('region', { name: 'Model key' })).not.toBeInTheDocument()
  })
})
