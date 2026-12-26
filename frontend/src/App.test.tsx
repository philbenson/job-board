import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App.tsx'
import type { MeBody } from './api/me.ts'

// Clerk replaced by a stand-in whose sign-in state each test sets, so no test
// reaches Clerk's servers.
const clerk = vi.hoisted(() => ({
  // Clerk's own load status; like Clerk's, Show renders nothing until ready.
  // Broken, the first of its parts on the page throws.
  status: 'ready' as 'loading' | 'ready' | 'error' | 'broken',
  signedIn: false,
  providerKeys: [] as (string | undefined)[],
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({
  ClerkProvider: (props: { publishableKey?: string; children: ReactNode }) => {
    clerk.providerKeys.push(props.publishableKey)
    return props.children
  },
  ClerkLoading: (props: { children: ReactNode }) => {
    if (clerk.status === 'broken') {
      throw new Error('Clerk broke')
    }
    return clerk.status === 'loading' ? props.children : null
  },
  ClerkFailed: (props: { children: ReactNode }) =>
    clerk.status === 'error' ? props.children : null,
  Show: (props: { when: string; children: ReactNode }) =>
    clerk.status === 'ready' &&
    (props.when === 'signed-in') === clerk.signedIn
      ? props.children
      : null,
  SignInButton: (props: { children: ReactNode }) => props.children,
  UserButton: () => <button type="button" aria-label="Open user menu" />,
  useAuth: () => ({
    isLoaded: clerk.status === 'ready',
    isSignedIn: clerk.signedIn,
    getToken: clerk.getToken,
  }),
}))

const PUBLISHABLE_KEY = 'pk_test_placeholder'

const SESSION_TOKEN = 'header.payload.signature'

const LOADING = 'Loading sign-in…'
const FAILED =
  'Sign-in could not load. Reload the page; if it goes on, something in the browser may be blocking it.'
const CHECKING = 'Confirming your sign-in with the service…'
const RECOGNISED = 'Signed in'
const REFUSED = 'The service did not accept your sign-in. Sign out, then sign in again.'
const UNAVAILABLE =
  'Could not confirm your sign-in with the service. This page asks again within a minute.'

function serviceNeverAnswers() {
  vi.stubGlobal(
    'fetch',
    vi.fn(() => new Promise<Response>(() => {})),
  )
}

// The health check never answers; /api/me answers as the test says.
function serviceAnswersMe(
  me: (init?: RequestInit) => Promise<Response>,
): ReturnType<typeof vi.fn> {
  const fetchMock = vi.fn((url: string, init?: RequestInit) =>
    url === '/api/me' ? me(init) : new Promise<Response>(() => {}),
  )
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const PERSON = { id: 7 } satisfies MeBody
const REFUSAL = { detail: 'sign-in required' }

// A body the contract allows, typed so it changes when the backend's does.
function answer(
  status: number,
  body: MeBody | typeof REFUSAL,
): Promise<Response> {
  return answerText(status, JSON.stringify(body))
}

// A body outside the contract, written out on purpose.
function answerText(status: number, text: string): Promise<Response> {
  return Promise.resolve(
    new Response(text, {
      status,
      headers: { 'Content-Type': 'application/json' },
    }),
  )
}

// A request that never answers, and fails the way fetch does when aborted.
function answerOnlyAbort(init?: RequestInit): Promise<Response> {
  return new Promise<Response>((_resolve, reject) => {
    init?.signal?.addEventListener('abort', () => {
      reject(new DOMException('The request was aborted', 'AbortError'))
    })
  })
}

describe('App', () => {
  beforeEach(() => {
    clerk.status = 'ready'
    clerk.signedIn = false
    clerk.providerKeys = []
    clerk.getToken.mockReset()
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it.each([undefined, '', '   '])(
    'says sign-in is not configured, without mounting Clerk, for the key %j',
    (publishableKey) => {
      serviceNeverAnswers()

      render(<App publishableKey={publishableKey} />)

      expect(
        screen.getByRole('heading', { level: 1, name: 'Job board' }),
      ).toBeInTheDocument()
      expect(
        screen.getByText(/job postings scored against it, best first/),
      ).toBeInTheDocument()
      expect(screen.getByRole('status')).toHaveTextContent(
        'Checking the service…',
      )
      expect(screen.getByText(/Sign-in is not configured/)).toHaveTextContent(
        'VITE_CLERK_PUBLISHABLE_KEY',
      )
      expect(clerk.providerKeys).toEqual([])
      expect(screen.queryByRole('button')).not.toBeInTheDocument()
    },
  )

  it.each([undefined, PUBLISHABLE_KEY])(
    'links to the licenses at its foot, with the key %j',
    (publishableKey) => {
      serviceNeverAnswers()

      render(<App publishableKey={publishableKey} />)

      expect(
        screen.getByRole('link', { name: 'Licenses of the software used here' }),
      ).toHaveAttribute('href', '/licenses.txt')
    },
  )

  it('offers Clerk sign-in, reachable by Tab, when signed out', async () => {
    serviceNeverAnswers()
    const user = userEvent.setup()

    render(<App publishableKey={PUBLISHABLE_KEY} />)
    await user.tab()

    expect(clerk.providerKeys[0]).toBe(PUBLISHABLE_KEY)
    expect(screen.getByRole('button', { name: 'Sign in' })).toHaveFocus()
    expect(screen.getByText('Checking the service…')).toBeInTheDocument()
    expect(screen.queryByText(/not configured/)).not.toBeInTheDocument()
    expect(screen.queryByText(LOADING)).not.toBeInTheDocument()
    expect(screen.queryByText(FAILED)).not.toBeInTheDocument()
  })

  it.each([
    ['says sign-in is loading while Clerk loads', 'loading', LOADING, FAILED],
    ['says sign-in could not load when Clerk fails', 'error', FAILED, LOADING],
  ] as const)(
    '%s, offering no sign-in',
    (_case, status, shown, notShown) => {
      serviceNeverAnswers()
      clerk.status = status

      render(<App publishableKey={PUBLISHABLE_KEY} />)

      expect(screen.getByText(shown)).toBeInTheDocument()
      expect(screen.queryByText(notShown)).not.toBeInTheDocument()
      expect(screen.queryByRole('button')).not.toBeInTheDocument()
    },
  )

  it("shows Clerk's user button, reachable by Tab, when signed in", async () => {
    serviceNeverAnswers()
    clerk.signedIn = true
    clerk.getToken.mockReturnValue(new Promise(() => {}))
    const user = userEvent.setup()

    render(<App publishableKey={PUBLISHABLE_KEY} />)
    await user.tab()

    expect(screen.getByRole('button', { name: 'Open user menu' })).toHaveFocus()
    expect(
      screen.queryByRole('button', { name: 'Sign in' }),
    ).not.toBeInTheDocument()
  })

  it('says that the page stopped working, under its name, when what holds the panels throws', () => {
    serviceNeverAnswers()
    // React writes each error that a boundary caught.
    const written = vi.spyOn(console, 'error').mockImplementation(() => {})
    clerk.status = 'broken'

    render(<App publishableKey={PUBLISHABLE_KEY} />)

    expect(screen.getByRole('heading', { level: 1, name: 'Job board' })).toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent(
      'This page stopped working. Reload it to try again.',
    )
    written.mockRestore()
  })

  describe('when signed in', () => {
    beforeEach(() => {
      clerk.signedIn = true
      clerk.getToken.mockResolvedValue(SESSION_TOKEN)
    })

    it('says signed in once the service recognises the session token', async () => {
      const fetchMock = serviceAnswersMe(() => answer(200, PERSON))

      render(<App publishableKey={PUBLISHABLE_KEY} />)

      expect(screen.getByText(CHECKING)).toBeInTheDocument()
      expect(await screen.findByText(RECOGNISED)).toBeInTheDocument()
      const meCall = fetchMock.mock.calls.find(([url]) => url === '/api/me')
      const init = meCall?.[1] as RequestInit | undefined
      expect(new Headers(init?.headers).get('Authorization')).toBe(
        `Bearer ${SESSION_TOKEN}`,
      )
    })

    it.each([
      ['the service refuses the token', () => answer(401, REFUSAL), REFUSED],
      [
        'the service answers 200 without an id',
        () => answer(200, REFUSAL),
        UNAVAILABLE,
      ],
      [
        'the service fails',
        () => answerText(503, '{"detail": "down"}'),
        UNAVAILABLE,
      ],
    ])(
      'never says signed in when %s',
      async (_case, reply, message) => {
        serviceAnswersMe(reply)

        render(<App publishableKey={PUBLISHABLE_KEY} />)

        expect(await screen.findByText(message)).toBeInTheDocument()
        expect(screen.queryByText(RECOGNISED)).not.toBeInTheDocument()
      },
    )

    it('gives up after five seconds without an answer, never saying signed in', async () => {
      vi.useFakeTimers()
      serviceAnswersMe(answerOnlyAbort)

      render(<App publishableKey={PUBLISHABLE_KEY} />)
      await act(() => vi.advanceTimersByTimeAsync(4_999))
      expect(screen.getByText(CHECKING)).toBeInTheDocument()
      await act(() => vi.advanceTimersByTimeAsync(1))

      expect(screen.getByText(UNAVAILABLE)).toBeInTheDocument()
      expect(screen.queryByText(RECOGNISED)).not.toBeInTheDocument()
    })

    it('gives up after five seconds when Clerk never gives a session token, never saying signed in', async () => {
      vi.useFakeTimers()
      clerk.getToken.mockReturnValue(new Promise(() => {}))
      const fetchMock = serviceAnswersMe(() => answer(200, PERSON))

      render(<App publishableKey={PUBLISHABLE_KEY} />)
      await act(() => vi.advanceTimersByTimeAsync(4_999))
      expect(screen.getByText(CHECKING)).toBeInTheDocument()
      await act(() => vi.advanceTimersByTimeAsync(1))

      expect(screen.getByText(UNAVAILABLE)).toBeInTheDocument()
      expect(screen.queryByText(RECOGNISED)).not.toBeInTheDocument()
      expect(fetchMock).not.toHaveBeenCalledWith('/api/me', expect.anything())
    })

    describe('and the page comes back into view', () => {
      function comesBack(): void {
        vi.spyOn(document, 'visibilityState', 'get').mockReturnValue('visible')
        act(() => {
          document.dispatchEvent(new Event('visibilitychange'))
        })
      }

      it('says signed in once the service that was away recognises the person', async () => {
        let asks = 0
        serviceAnswersMe(() => {
          asks += 1
          return asks === 1 ? answerText(503, 'down') : answer(200, PERSON)
        })
        render(<App publishableKey={PUBLISHABLE_KEY} />)
        expect(await screen.findByText(UNAVAILABLE)).toBeInTheDocument()

        comesBack()

        expect(await screen.findByText(RECOGNISED)).toBeInTheDocument()
        expect(screen.queryByText(UNAVAILABLE)).not.toBeInTheDocument()
      })

      it('says that the service has begun to refuse the person, and keeps its line until it knows', async () => {
        let refuse: (response: Response) => void = () => {}
        let asks = 0
        serviceAnswersMe(() => {
          asks += 1
          return asks === 1
            ? answer(200, PERSON)
            : new Promise<Response>((resolve) => {
                refuse = resolve
              })
        })
        render(<App publishableKey={PUBLISHABLE_KEY} />)
        expect(await screen.findByText(RECOGNISED)).toBeInTheDocument()

        comesBack()

        await vi.waitFor(() => {
          expect(asks).toBe(2)
        })
        expect(screen.getByText(RECOGNISED)).toBeInTheDocument()
        refuse(await answer(401, REFUSAL))
        expect(await screen.findByText(REFUSED)).toBeInTheDocument()
      })

      it('gives up a check still out, and never shows its answer', async () => {
        const signals: (AbortSignal | null | undefined)[] = []
        const answers: ((response: Response) => void)[] = []
        serviceAnswersMe((init) => {
          signals.push(init?.signal)
          return new Promise<Response>((resolve) => {
            answers.push(resolve)
          })
        })
        render(<App publishableKey={PUBLISHABLE_KEY} />)
        await vi.waitFor(() => {
          expect(answers).toHaveLength(1)
        })

        comesBack()

        await vi.waitFor(() => {
          expect(answers).toHaveLength(2)
        })
        expect(signals[0]?.aborted).toBe(true)
        answers[1]?.(await answer(200, PERSON))
        expect(await screen.findByText(RECOGNISED)).toBeInTheDocument()
        await act(async () => {
          answers[0]?.(await answer(401, REFUSAL))
        })
        expect(screen.getByText(RECOGNISED)).toBeInTheDocument()
      })
    })

    describe('and a check of the sign-in has no answer', () => {
      type MeReply = () => Promise<Response>
      const recognised: MeReply = () => answer(200, PERSON)
      const refused: MeReply = () => answer(401, REFUSAL)
      const down: MeReply = () => answerText(503, 'down')

      function showPage(state: DocumentVisibilityState): void {
        vi.spyOn(document, 'visibilityState', 'get').mockReturnValue(state)
        act(() => {
          document.dispatchEvent(new Event('visibilitychange'))
        })
      }

      async function pass(milliseconds: number): Promise<void> {
        await act(() => vi.advanceTimersByTimeAsync(milliseconds))
      }

      /** The app once its first check is over; the last reply comes again and again. */
      async function shown(...replies: MeReply[]) {
        vi.useFakeTimers()
        showPage('visible')
        const asked = vi.fn(() => (replies.length > 1 ? replies.shift() : replies[0])?.() ?? down())
        serviceAnswersMe(asked)
        const { unmount } = render(<App publishableKey={PUBLISHABLE_KEY} />)
        await pass(0)
        expect(asked).toHaveBeenCalledTimes(1)
        return { asked, unmount }
      }

      it.each([
        ['Signed in', recognised, RECOGNISED],
        ['that it was not accepted', refused, REFUSED],
      ])('goes on saying %s, and asks again a minute later', async (_what, first, line) => {
        const { asked } = await shown(first, down, down, first === refused ? recognised : refused)

        showPage('visible')
        await pass(0)
        expect(asked).toHaveBeenCalledTimes(2)
        expect(screen.getByText(line)).toBeInTheDocument()

        await pass(59_999)
        expect(asked).toHaveBeenCalledTimes(2)
        await pass(1)
        expect(asked).toHaveBeenCalledTimes(3)
        expect(screen.getByText(line)).toBeInTheDocument()

        await pass(60_000)
        expect(asked).toHaveBeenCalledTimes(4)
        expect(screen.queryByText(line)).not.toBeInTheDocument()
      })

      it('says so while there has been none, asking each minute until one comes', async () => {
        const { asked } = await shown(down, down, recognised)
        expect(screen.getByText(UNAVAILABLE)).toBeInTheDocument()

        await pass(60_000)
        expect(screen.getByText(UNAVAILABLE)).toBeInTheDocument()
        await pass(60_000)

        expect(screen.getByText(RECOGNISED)).toBeInTheDocument()
        await pass(300_000)
        expect(asked).toHaveBeenCalledTimes(3)
      })

      it('asks no more while the page is hidden, and at once when it shows again', async () => {
        const { asked } = await shown(down, recognised)

        showPage('hidden')
        await pass(300_000)
        expect(asked).toHaveBeenCalledTimes(1)
        showPage('visible')
        await pass(0)

        expect(asked).toHaveBeenCalledTimes(2)
        expect(screen.getByText(RECOGNISED)).toBeInTheDocument()
      })

      it('asks no more once the page has gone', async () => {
        const { asked, unmount } = await shown(down)

        unmount()
        await pass(120_000)

        expect(asked).toHaveBeenCalledTimes(1)
      })
    })

    it('treats a missing session token as refused, without asking the service', async () => {
      clerk.getToken.mockResolvedValue(null)
      const fetchMock = serviceAnswersMe(() => answer(200, PERSON))

      render(<App publishableKey={PUBLISHABLE_KEY} />)

      expect(await screen.findByText(REFUSED)).toBeInTheDocument()
      expect(fetchMock).not.toHaveBeenCalledWith('/api/me', expect.anything())
    })

    it('says it could not confirm the sign-in when the session token cannot be had', async () => {
      clerk.getToken.mockRejectedValue(new Error('network'))
      const fetchMock = serviceAnswersMe(() => answer(200, PERSON))

      render(<App publishableKey={PUBLISHABLE_KEY} />)

      expect(await screen.findByText(UNAVAILABLE)).toBeInTheDocument()
      expect(fetchMock).not.toHaveBeenCalledWith('/api/me', expect.anything())
    })
  })
})
