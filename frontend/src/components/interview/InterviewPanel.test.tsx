import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { InterviewBody } from '../../api/interview.ts'
import { RELOAD, SIGN_IN_AGAIN } from '../../api/request.ts'
import {
  callsTo,
  heldInterviewReply,
  interviewAnswer,
  interviewWith,
  NEWER_INTERVIEW,
  stubInterviewService,
} from '../../test/interviewAnswers.ts'
import { GOOGLE } from '../../test/providerAnswers.ts'
import { failureSentence } from '../wording/interviewFailures.ts'
import { InterviewPanel } from './InterviewPanel.tsx'

// Clerk replaced by a stand-in that hands out a session token, so no test
// reaches Clerk's servers.
const clerk = vi.hoisted(() => ({
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken: clerk.getToken }),
}))

const SESSION_TOKEN = 'header.payload.signature'

const LOADING = 'Loading your interview…'
const NOT_LOADED = 'Could not load your interview.'
const INTRODUCTION =
  'The interviewer reads your resume’s text, asks you one question at a time, and saves what it learns into your profile beside it. It runs on your own key. Each job is rated once. Rating starts half an hour after your last change to your profile.'
const NEEDS_KEY = 'Save a working key above first'
const NEEDS_TEXT = 'Check your resume’s text above first'
const STARTING = 'Starting the interview…'
const TAKING_TURN = 'The interviewer is taking its turn…'
const FINISHED =
  'The interview is finished. Your profile holds what it saved, and you can edit it at any time.'
const ALREADY_STARTED = 'Your interview has already started.'
const NOT_STARTED = 'Could not start the interview. Try again.'
const SENDING = 'Sending your answer…'
const NOT_SENT = 'Could not send your answer. Try again.'
const GONE_ON = 'Your answer was not sent, and the interview has gone on since.'
const LOST_TOUCH = 'Lost touch with the service; still trying'
const REPLIED = 'The interviewer replied.'
const ENDED = 'The interview has ended.'
const CHANGED = 'The interview has changed since it was read. Try again.'
const NO_INTERVIEW = 'No interview started.'
const RETRYING = 'Trying the turn again…'
const NOT_RETRIED = 'Could not try the turn again. Try again.'
const RETRY_UNSURE = 'Could not tell whether the turn was tried again. Try again.'
const CONFIRM = 'Delete this conversation? Your profile keeps what the interview saved.'
const DELETING = 'Deleting the conversation…'
const NOT_DELETED = 'Could not delete the conversation. Try again.'

const QUESTION = 'Which titles are you aiming for next?'
const STEP = '1f0a-second-question'

// A conversation with one line of each kind, as the backend reads it.
const CONVERSATION: InterviewBody['entries'] = [
  { kind: 'notice', text: 'The interviewer read your resume.' },
  { kind: 'interviewer', text: 'Hello. What kind of work do you want next?' },
  { kind: 'person', text: 'Platform work,\nideally on a small team.' },
  { kind: 'saved', section: 'deal_breakers' },
  { kind: 'interviewer', text: QUESTION },
]

function always(body: InterviewBody) {
  return () => interviewAnswer(200, body)
}

function panel(): HTMLElement {
  return screen.getByRole('region', { name: 'Interview' })
}

function heading(): HTMLElement {
  return screen.getByRole('heading', { level: 2, name: 'Interview' })
}

function status(): HTMLElement {
  return within(panel()).getByRole('status')
}

function alertLine(): HTMLElement {
  return within(panel()).getByRole('alert')
}

function startButton(): HTMLElement {
  return screen.getByRole('button', { name: 'Start the interview' })
}

function retryButton(): HTMLElement {
  return screen.getByRole('button', { name: 'Retry interview' })
}

function answerBox(): HTMLTextAreaElement {
  return screen.getByLabelText<HTMLTextAreaElement>('Your answer')
}

function sendButton(): HTMLElement {
  return screen.getByRole('button', { name: 'Send' })
}

function showPage(state: DocumentVisibilityState): void {
  vi.spyOn(document, 'visibilityState', 'get').mockReturnValue(state)
  act(() => {
    document.dispatchEvent(new Event('visibilitychange'))
  })
}

function lines(): string[] {
  const list = within(panel()).getByRole('list', { name: 'Conversation' })
  return within(list)
    .getAllByRole('listitem')
    .map((item) => item.textContent ?? '')
}

describe('InterviewPanel', () => {
  beforeEach(() => {
    clerk.getToken.mockReset()
    clerk.getToken.mockResolvedValue(SESSION_TOKEN)
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
    vi.restoreAllMocks()
  })

  describe('loading', () => {
    it('mounts its status and alert lines, says it is loading, and reads with the token', async () => {
      const read = heldInterviewReply()
      const fetchMock = stubInterviewService({ read: read.reply })

      render(<InterviewPanel />)

      expect(heading()).toHaveAttribute('tabindex', '-1')
      expect(status()).toHaveTextContent(LOADING)
      expect(alertLine()).toHaveTextContent('')
      await vi.waitFor(() => {
        expect(read.count()).toBe(1)
      })
      const [init] = callsTo(fetchMock, 'read')
      expect(new Headers(init?.headers).get('Authorization')).toBe(`Bearer ${SESSION_TOKEN}`)

      await act(() => read.finish(200, interviewWith()))

      expect(status()).toHaveTextContent('')
      expect(screen.getByText(INTRODUCTION)).toBeVisible()
    })

    it('aborts its first read when the panel goes', async () => {
      const read = heldInterviewReply()
      const fetchMock = stubInterviewService({ read: read.reply })
      render(<InterviewPanel />)
      await vi.waitFor(() => {
        expect(read.count()).toBe(1)
      })

      cleanup()

      expect(callsTo(fetchMock, 'read')[0]?.signal?.aborted).toBe(true)
    })

    it('says the interview could not load when the service does not answer', async () => {
      stubInterviewService({ read: () => interviewAnswer(500) })

      render(<InterviewPanel />)

      expect(await screen.findByText(NOT_LOADED)).toBe(alertLine())
      expect(status()).toHaveTextContent('')
      expect(retryButton()).toBeVisible()
    })

    it('says to reload the page when it is older than the service, which names what it does not know', async () => {
      stubInterviewService({ read: () => interviewAnswer(200, NEWER_INTERVIEW) })

      render(<InterviewPanel />)

      expect(await screen.findByText(RELOAD)).toBe(alertLine())
    })

    it('reads again from Retry, held while the read is out, and hands focus to the heading once it loads', async () => {
      const user = userEvent.setup()
      const read = heldInterviewReply()
      stubInterviewService({ read: read.reply })
      render(<InterviewPanel />)
      await vi.waitFor(() => {
        expect(read.count()).toBe(1)
      })
      await act(() => read.finish(500))

      await user.click(retryButton())

      expect(status()).toHaveTextContent(LOADING)
      expect(alertLine()).toHaveTextContent('')
      expect(retryButton()).toHaveAttribute('aria-disabled', 'true')
      expect(retryButton()).toHaveFocus()
      await vi.waitFor(() => {
        expect(read.count()).toBe(2)
      })
      await user.click(retryButton())
      expect(read.count()).toBe(2)

      await act(() => read.finish(200, interviewWith()))

      expect(screen.getByText(INTRODUCTION)).toBeVisible()
      expect(status()).toHaveTextContent('')
      expect(screen.queryByRole('button', { name: 'Retry interview' })).toBeNull()
      expect(heading()).toHaveFocus()
    })

    it('says so again, and offers Retry again, when the read from Retry fails too', async () => {
      const user = userEvent.setup()
      let reads = 0
      stubInterviewService({
        read: () => {
          reads += 1
          return interviewAnswer(500)
        },
      })
      render(<InterviewPanel />)
      await user.click(await screen.findByRole('button', { name: 'Retry interview' }))

      expect(await screen.findByText(NOT_LOADED)).toBe(alertLine())
      expect(reads).toBe(2)
      expect(retryButton()).toHaveAttribute('aria-disabled', 'false')
      expect(retryButton()).toHaveFocus()
    })

    it('says to sign in when there is no session token, and asks nothing', async () => {
      clerk.getToken.mockResolvedValue(null)
      const fetchMock = stubInterviewService({})

      render(<InterviewPanel />)

      expect(await screen.findByText('The service did not accept your sign-in. Sign in again.')).toBe(
        alertLine(),
      )
      expect(fetchMock).not.toHaveBeenCalled()
    })
  })

  describe('before a start', () => {
    it('says what the interviewer does and offers the start when nothing is missing', async () => {
      stubInterviewService({ read: always(interviewWith()) })

      render(<InterviewPanel />)

      expect(await screen.findByText(INTRODUCTION)).toBeVisible()
      expect(startButton()).toBeVisible()
      expect(within(panel()).queryByText(/model calls used/)).toBeNull()
      expect(within(panel()).queryByRole('list', { name: 'Conversation' })).toBeNull()
    })

    it('names each thing a start still needs, one line each, and offers no start', async () => {
      stubInterviewService({
        read: always(interviewWith({ missing: ['working-key', 'checked-resume-text'] })),
      })

      render(<InterviewPanel />)

      const needs = await screen.findByRole('list', { name: 'Before the interview' })
      expect(
        within(needs)
          .getAllByRole('listitem')
          .map((item) => item.textContent),
      ).toEqual([NEEDS_KEY, NEEDS_TEXT])
      expect(screen.queryByRole('button', { name: 'Start the interview' })).toBeNull()
    })

    it('names only the key when only the key is missing', async () => {
      stubInterviewService({ read: always(interviewWith({ missing: ['working-key'] })) })

      render(<InterviewPanel />)

      expect(await screen.findByText(NEEDS_KEY)).toBeVisible()
      expect(screen.queryByText(NEEDS_TEXT)).toBeNull()
    })
  })

  describe('starting', () => {
    it('starts with the token, holds Start while it runs, then shows the turn running with focus on the heading', async () => {
      const user = userEvent.setup()
      const start = heldInterviewReply()
      const fetchMock = stubInterviewService({ read: always(interviewWith()), start: start.reply })
      render(<InterviewPanel />)
      await user.click(await screen.findByRole('button', { name: 'Start the interview' }))

      expect(startButton()).toHaveAttribute('aria-disabled', 'true')
      expect(startButton()).toHaveFocus()
      expect(status()).toHaveTextContent(STARTING)
      await user.click(startButton())
      expect(start.count()).toBe(1)
      const [init] = callsTo(fetchMock, 'start')
      expect(new Headers(init?.headers).get('Authorization')).toBe(`Bearer ${SESSION_TOKEN}`)

      await act(() => start.finish(202, interviewWith({ status: 'running' })))

      expect(heading()).toHaveFocus()
      expect(status()).toHaveTextContent(TAKING_TURN)
      expect(screen.queryByRole('button', { name: 'Start the interview' })).toBeNull()
      expect(screen.queryByText(INTRODUCTION)).toBeNull()
      expect(within(panel()).getByText('0 of 60 model calls used')).toBeVisible()
    })

    it('aborts a start out when the panel goes', async () => {
      const user = userEvent.setup()
      const start = heldInterviewReply()
      const fetchMock = stubInterviewService({ read: always(interviewWith()), start: start.reply })
      render(<InterviewPanel />)
      await user.click(await screen.findByRole('button', { name: 'Start the interview' }))
      await vi.waitFor(() => {
        expect(start.count()).toBe(1)
      })

      cleanup()

      expect(callsTo(fetchMock, 'start')[0]?.signal?.aborted).toBe(true)
    })

    it('shows the backend sentence when the start is refused, and reads the interview it describes', async () => {
      const user = userEvent.setup()
      let reads = 0
      const fetchMock = stubInterviewService({
        read: () => {
          reads += 1
          return interviewAnswer(
            200,
            reads === 1 ? interviewWith() : interviewWith({ status: 'running', entries: CONVERSATION.slice(0, 1) }),
          )
        },
        start: () => interviewAnswer(409, { detail: ALREADY_STARTED }),
      })
      render(<InterviewPanel />)

      await user.click(await screen.findByRole('button', { name: 'Start the interview' }))

      expect(await screen.findByText(TAKING_TURN)).toBe(status())
      expect(alertLine()).toHaveTextContent(ALREADY_STARTED)
      expect(callsTo(fetchMock, 'read')).toHaveLength(2)
      expect(screen.queryByRole('button', { name: 'Start the interview' })).toBeNull()
      expect(heading()).toHaveFocus()
    })

    it('lets a start out finish when Clerk hands the panel a new token function', async () => {
      const start = heldInterviewReply()
      stubInterviewService({ read: always(interviewWith()), start: start.reply })
      const { rerender } = render(<InterviewPanel />)
      fireEvent.click(await screen.findByRole('button', { name: 'Start the interview' }))
      await vi.waitFor(() => {
        expect(start.count()).toBe(1)
      })
      const first = clerk.getToken
      clerk.getToken = vi.fn<() => Promise<string | null>>().mockResolvedValue(SESSION_TOKEN)
      try {
        rerender(<InterviewPanel />)

        await act(() => start.finish(202, interviewWith({ status: 'running' })))

        expect(status()).toHaveTextContent(TAKING_TURN)
        expect(screen.queryByRole('button', { name: 'Start the interview' })).toBeNull()
      } finally {
        clerk.getToken = first
      }
    })

    it('says the start did not go through when the service does not answer', async () => {
      const user = userEvent.setup()
      const fetchMock = stubInterviewService({
        read: always(interviewWith()),
        start: () => interviewAnswer(500),
      })
      render(<InterviewPanel />)

      await user.click(await screen.findByRole('button', { name: 'Start the interview' }))

      expect(await screen.findByText(NOT_STARTED)).toBe(alertLine())
      expect(callsTo(fetchMock, 'read')).toHaveLength(2)
      expect(startButton()).toHaveAttribute('aria-disabled', 'false')
    })
  })

  describe('the conversation', () => {
    it('names each speaker in words, and each saved section by its profile heading', async () => {
      stubInterviewService({
        read: always(interviewWith({ status: 'waiting', question: QUESTION, step: STEP, entries: CONVERSATION })),
      })

      render(<InterviewPanel />)

      await screen.findByRole('list', { name: 'Conversation' })
      expect(lines()).toEqual([
        'Job boardThe interviewer read your resume.',
        'InterviewerHello. What kind of work do you want next?',
        'YouPlatform work,\nideally on a small team.',
        'Saved to your profile: Deal-breakers',
        `Interviewer${QUESTION}`,
      ])
    })

    it('shows what was said as plain text with its line breaks, never as markup', async () => {
      const said = 'Line one\n<b>not bold</b>\n**not bold either**'
      const entries: InterviewBody['entries'] = [
        { kind: 'person', text: said },
        { kind: 'interviewer', text: QUESTION },
      ]
      stubInterviewService({
        read: always(interviewWith({ status: 'waiting', question: QUESTION, step: STEP, entries })),
      })

      render(<InterviewPanel />)

      const shown = await screen.findByText(
        (_content, element) => element?.classList.contains('said') === true && element.textContent === said,
      )
      expect(shown.childElementCount).toBe(0)
    })

    it('says the turn is running while the interviewer takes it, with no answer box', async () => {
      stubInterviewService({
        read: always(interviewWith({ status: 'running', entries: CONVERSATION.slice(0, 3), model_calls: 2 })),
      })

      render(<InterviewPanel />)

      expect(await screen.findByText(TAKING_TURN)).toBe(status())
      expect(lines()).toHaveLength(3)
      expect(screen.queryByLabelText('Your answer')).toBeNull()
      expect(within(panel()).getByText('2 of 60 model calls used')).toBeVisible()
    })
  })

  describe('the end of the interview', () => {
    it('says the interview is finished, with the calls it used', async () => {
      stubInterviewService({
        read: always(interviewWith({ status: 'finished', entries: CONVERSATION, model_calls: 14 })),
      })

      render(<InterviewPanel />)

      expect(await screen.findByText(FINISHED)).toBeVisible()
      expect(status()).toBeEmptyDOMElement()
      expect(within(panel()).getByText('14 of 60 model calls used')).toBeVisible()
      expect(lines()).toHaveLength(5)
      expect(screen.queryByLabelText('Your answer')).toBeNull()
    })

    it('says the interview reached its limit, naming the limit', async () => {
      stubInterviewService({
        read: always(
          interviewWith({ status: 'stopped', entries: CONVERSATION, model_calls: 40, model_call_limit: 40 }),
        ),
      })

      render(<InterviewPanel />)

      expect(
        await screen.findByText(
          'The interview reached its limit of 40 model calls. Your profile holds what it saved, and you can edit it at any time.',
        ),
      ).toBeVisible()
      expect(within(panel()).getByText('40 of 40 model calls used')).toBeVisible()
    })

    it.each([
      [
        'no-credit',
        'The account of the key this ran on is out of credit, or has reached a spending limit: one you set, or the monthly one of its usage tier. See How to get a key, above.',
      ],
      [
        'not-permitted',
        `The key this ran on is not allowed to use the model this needs. If you have saved another key since, just try again. If this ran on the Google key saved above, the model it may not use is Gemini Neon. ${GOOGLE.not_permitted_advice}`,
      ],
    ] as const)('says in the alert line why the last turn failed: %s', async (failure, sentence) => {
      stubInterviewService({
        read: always(
          interviewWith({ status: 'failed', failure, entries: CONVERSATION.slice(0, 3) }),
        ),
      })

      render(<InterviewPanel provider={GOOGLE} />)

      expect(await screen.findByText(sentence)).toBe(alertLine())
      expect(lines()).toHaveLength(3)
      expect(screen.queryByLabelText('Your answer')).toBeNull()
    })
  })

  describe('answering', () => {
    const WAITING = interviewWith({
      status: 'waiting',
      question: QUESTION,
      step: STEP,
      entries: CONVERSATION,
      model_calls: 3,
    })

    it('names the question and the count as the box describes itself, counting in code points', async () => {
      stubInterviewService({ read: always(WAITING) })
      render(<InterviewPanel />)

      expect(await screen.findByLabelText('Your answer')).toHaveAccessibleDescription(
        `${QUESTION} 0 of 4,000 characters`,
      )
      fireEvent.change(answerBox(), { target: { value: '🙂'.repeat(4_000) } })

      expect(answerBox()).toHaveAccessibleDescription(`${QUESTION} 4,000 of 4,000 characters`)
      expect(sendButton()).toHaveAttribute('aria-disabled', 'false')
    })

    it.each([
      ['a trailing line break', `${'a'.repeat(4_000)}\n`],
      ['letters and accents typed apart, which the backend composes', 'é'.repeat(4_000)],
    ])('counts an answer as the backend stores it, so 4,000 characters and %s can be sent', async (_shape, typed) => {
      const fetchMock = stubInterviewService({ read: always(WAITING) })
      render(<InterviewPanel />)
      await screen.findByLabelText('Your answer')

      fireEvent.change(answerBox(), { target: { value: typed } })

      expect(answerBox()).toHaveAccessibleDescription(`${QUESTION} 4,000 of 4,000 characters`)
      expect(sendButton()).toHaveAttribute('aria-disabled', 'false')
      fireEvent.click(sendButton())
      await vi.waitFor(() => {
        expect(callsTo(fetchMock, 'answer')).toHaveLength(1)
      })
    })

    it('holds Send, sending nothing, while the box shows only spaces or more than 4,000 characters', async () => {
      const fetchMock = stubInterviewService({ read: always(WAITING) })
      render(<InterviewPanel />)
      await screen.findByLabelText('Your answer')

      expect(sendButton()).toHaveAttribute('aria-disabled', 'true')
      fireEvent.change(answerBox(), { target: { value: ' \n\t ' } })
      expect(sendButton()).toHaveAttribute('aria-disabled', 'true')
      fireEvent.click(sendButton())
      fireEvent.change(answerBox(), { target: { value: 'a'.repeat(4_001) } })
      expect(answerBox()).toHaveAccessibleDescription(`${QUESTION} 4,001 of 4,000 characters`)
      expect(sendButton()).toHaveAttribute('aria-disabled', 'true')
      fireEvent.click(sendButton())

      expect(callsTo(fetchMock, 'answer')).toHaveLength(0)
    })

    it('sends several lines as typed, and holds the box and Send while the answer is out, focus kept', async () => {
      const user = userEvent.setup()
      const answer = heldInterviewReply()
      const fetchMock = stubInterviewService({ read: always(WAITING), answer: answer.reply })
      render(<InterviewPanel />)
      await user.type(await screen.findByLabelText('Your answer'), 'Staff engineer{Enter}or principal')

      await user.click(sendButton())

      const [init] = callsTo(fetchMock, 'answer')
      expect(new Headers(init?.headers).get('Authorization')).toBe(`Bearer ${SESSION_TOKEN}`)
      expect(new Headers(init?.headers).get('Content-Type')).toBe('application/json')
      expect(JSON.parse(String(init?.body))).toEqual({ text: 'Staff engineer\nor principal', step: STEP })
      expect(status()).toHaveTextContent(SENDING)
      expect(sendButton()).toHaveFocus()
      expect(sendButton()).toHaveAttribute('aria-disabled', 'true')
      expect(answerBox()).toHaveAttribute('readonly')
      expect(answerBox()).toHaveAttribute('aria-disabled', 'true')
      fireEvent.change(answerBox(), { target: { value: 'something else' } })
      expect(answerBox()).toHaveValue('Staff engineer\nor principal')
      await user.click(sendButton())
      expect(answer.count()).toBe(1)
    })

    it('shows the sent answer last, holds the emptied box while the turn runs, and drops the line once the conversation holds it', async () => {
      vi.useFakeTimers()
      const read = heldInterviewReply()
      stubInterviewService({
        read: read.reply,
        answer: () =>
          interviewAnswer(202, { ...WAITING, status: 'running', question: null, step: null }),
      })
      render(<InterviewPanel />)
      await act(() => vi.advanceTimersByTimeAsync(0))
      await act(() => read.finish(200, WAITING))
      fireEvent.change(answerBox(), { target: { value: 'Staff engineer\nor principal' } })
      sendButton().focus()

      fireEvent.click(sendButton())
      await act(() => vi.advanceTimersByTimeAsync(0))

      expect(lines().at(-1)).toBe('You (sent)Staff engineer\nor principal')
      expect(lines()).toHaveLength(CONVERSATION.length + 1)
      expect(status()).toHaveTextContent(TAKING_TURN)
      expect(answerBox()).toHaveValue('')
      expect(answerBox()).toHaveAttribute('readonly')
      expect(answerBox()).toHaveAccessibleDescription('0 of 4,000 characters')
      expect(sendButton()).toHaveFocus()

      await act(() => vi.advanceTimersByTimeAsync(2_000))
      await act(() =>
        read.finish(
          200,
          interviewWith({
            status: 'running',
            entries: [...CONVERSATION, { kind: 'person', text: 'Staff engineer\nor principal' }],
          }),
        ),
      )

      expect(lines().at(-1)).toBe('YouStaff engineer\nor principal')
      expect(lines()).toHaveLength(CONVERSATION.length + 1)
    })

    it.each([
      ['keeps focus on Send when the next question comes', 'waiting', 'Send'],
      ['hands focus to the heading when the interview ends instead', 'finished', 'heading'],
    ] as const)('%s', async (_name, ending, focused) => {
      vi.useFakeTimers()
      const read = heldInterviewReply()
      stubInterviewService({
        read: read.reply,
        answer: () => interviewAnswer(202, { ...WAITING, status: 'running', question: null, step: null }),
      })
      render(<InterviewPanel />)
      await act(() => vi.advanceTimersByTimeAsync(0))
      await act(() => read.finish(200, WAITING))
      fireEvent.change(answerBox(), { target: { value: 'Staff engineer' } })
      sendButton().focus()
      fireEvent.click(sendButton())
      await act(() => vi.advanceTimersByTimeAsync(0))
      await act(() => vi.advanceTimersByTimeAsync(2_000))

      await act(() =>
        read.finish(200, {
          ...WAITING,
          status: ending,
          question: ending === 'waiting' ? QUESTION : null,
          step: ending === 'waiting' ? STEP : null,
          entries: [...CONVERSATION, { kind: 'person', text: 'Staff engineer' }],
        }),
      )

      expect(focused === 'Send' ? sendButton() : heading()).toHaveFocus()
    })

    it('shows the answer just sent, and the sentence of a refusal, as plain text and never as markup', async () => {
      const user = userEvent.setup()
      const said = '<b>not bold</b> **not bold either**'
      const refusal = 'Not <i>now</i> <img src="x">'
      let answers = 0
      stubInterviewService({
        read: always(WAITING),
        answer: () => {
          answers += 1
          return answers === 1
            ? interviewAnswer(409, { detail: refusal })
            : interviewAnswer(202, { ...WAITING, status: 'running', question: null, step: null })
        },
      })
      render(<InterviewPanel />)
      await user.type(await screen.findByLabelText('Your answer'), said)

      await user.click(sendButton())

      await vi.waitFor(() => {
        expect(alertLine().textContent).toBe(refusal)
      })
      expect(alertLine().childElementCount).toBe(0)

      await user.click(sendButton())

      const sent = (await screen.findByText('You (sent)')).nextElementSibling
      expect(sent?.textContent).toBe(said)
      expect(sent?.childElementCount).toBe(0)
    })

    it('drops the sent line when a read finds the turn no longer running', async () => {
      vi.useFakeTimers()
      const read = heldInterviewReply()
      stubInterviewService({
        read: read.reply,
        answer: () => interviewAnswer(202, { ...WAITING, status: 'running', question: null, step: null }),
      })
      render(<InterviewPanel />)
      await act(() => vi.advanceTimersByTimeAsync(0))
      await act(() => read.finish(200, WAITING))
      fireEvent.change(answerBox(), { target: { value: 'Staff engineer' } })
      fireEvent.click(sendButton())
      await act(() => vi.advanceTimersByTimeAsync(0))
      await act(() => vi.advanceTimersByTimeAsync(2_000))

      await act(() =>
        read.finish(200, { ...WAITING, status: 'failed', failure: 'interrupted', question: null, step: null }),
      )

      expect(lines()).toHaveLength(CONVERSATION.length)
      expect(screen.queryByText('You (sent)')).toBeNull()
    })

    it('shows the refusal while a turn runs, reads the running turn, and keeps the text for its next question', async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true })
      const user = userEvent.setup({ advanceTimers: (ms) => vi.advanceTimersByTime(ms) })
      const sentence = 'The interview is taking its turn; wait for it to finish.'
      let reads = 0
      const fetchMock = stubInterviewService({
        read: () => {
          reads += 1
          return interviewAnswer(200, reads === 2 ? { ...WAITING, status: 'running', question: null, step: null } : WAITING)
        },
        answer: () => interviewAnswer(409, { detail: sentence }),
      })
      render(<InterviewPanel />)
      await user.type(await screen.findByLabelText('Your answer'), 'Staff engineer')

      await user.click(sendButton())

      expect(await screen.findByText(TAKING_TURN)).toBe(status())
      expect(alertLine()).toHaveTextContent(sentence)
      expect(callsTo(fetchMock, 'read')).toHaveLength(2)
      expect(screen.queryByLabelText('Your answer')).toBeNull()
      expect(heading()).toHaveFocus()
      await act(() => vi.advanceTimersByTimeAsync(2_000))
      expect(answerBox()).toHaveValue('Staff engineer')
      expect(alertLine()).toHaveTextContent('')
    })

    it('says how the turn ended, not the refusal that came while it ran', async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true })
      const user = userEvent.setup({ advanceTimers: (ms) => vi.advanceTimersByTime(ms) })
      const refusal = 'The interview is taking its turn; wait for it to finish.'
      const ended = { ...WAITING, question: null, step: null }
      const reads: InterviewBody[] = [
        WAITING,
        { ...ended, status: 'running' },
        { ...ended, status: 'failed', failure: 'interrupted' },
      ]
      stubInterviewService({
        read: () => interviewAnswer(200, reads.shift()),
        answer: () => interviewAnswer(409, { detail: refusal }),
      })
      render(<InterviewPanel />)
      await user.type(await screen.findByLabelText('Your answer'), 'Staff engineer')
      await user.click(sendButton())
      await vi.waitFor(() => {
        expect(status()).toHaveTextContent(TAKING_TURN)
      })

      await act(() => vi.advanceTimersByTimeAsync(2_000))

      expect(status()).toHaveTextContent('')
      expect(alertLine()).toHaveTextContent(failureSentence('interrupted', null))
    })

    it('names a notice that asks for the answer by the answer box, when it is the newest line', async () => {
      const notice =
        'Sorry, I could not work that answer into your profile. Could you say it again, more simply?'
      stubInterviewService({
        read: always({
          ...WAITING,
          question: notice,
          entries: [...CONVERSATION, { kind: 'person', text: 'Both' }, { kind: 'notice', text: notice }],
        }),
      })
      render(<InterviewPanel />)

      expect(await screen.findByLabelText('Your answer')).toHaveAccessibleDescription(
        `${notice} 0 of 4,000 characters`,
      )
    })

    it('shows the refusal when the interview no longer waits, and reads how it ended', async () => {
      const user = userEvent.setup()
      const sentence = 'The interview is not waiting on an answer.'
      let reads = 0
      const fetchMock = stubInterviewService({
        read: () => {
          reads += 1
          return interviewAnswer(200, reads === 1 ? WAITING : { ...WAITING, status: 'finished', question: null, step: null })
        },
        answer: () => interviewAnswer(409, { detail: sentence }),
      })
      render(<InterviewPanel />)
      await user.type(await screen.findByLabelText('Your answer'), 'Staff engineer')

      await user.click(sendButton())

      expect(await screen.findByText(FINISHED)).toBeVisible()
      expect(alertLine()).toHaveTextContent(sentence)
      expect(callsTo(fetchMock, 'read')).toHaveLength(2)
      expect(screen.queryByLabelText('Your answer')).toBeNull()
      expect(heading()).toHaveFocus()
    })

    it('reads the interview again when it changed since it was read, keeping the text under the newest question', async () => {
      const user = userEvent.setup()
      const newest = 'And which places would you work from?'
      let reads = 0
      const fetchMock = stubInterviewService({
        read: () => {
          reads += 1
          return interviewAnswer(
            200,
            reads === 1
              ? WAITING
              : {
                  ...WAITING,
                  question: newest,
                  step: 'the-newest-step',
                  entries: [...CONVERSATION, { kind: 'interviewer', text: newest }],
                },
          )
        },
        answer: () => interviewAnswer(409, { detail: CHANGED }),
      })
      render(<InterviewPanel />)
      await user.type(await screen.findByLabelText('Your answer'), 'Staff engineer')

      await user.click(sendButton())

      await vi.waitFor(() => {
        expect(lines().at(-1)).toBe(`Interviewer${newest}`)
      })
      expect(alertLine()).toHaveTextContent(CHANGED)
      expect(callsTo(fetchMock, 'read')).toHaveLength(2)
      expect(answerBox()).toHaveValue('Staff engineer')
      expect(answerBox()).toHaveAccessibleDescription(`${newest} 14 of 4,000 characters`)
      await user.click(sendButton())
      const steps = callsTo(fetchMock, 'answer').map((init) => JSON.parse(String(init?.body)).step)
      expect(steps).toEqual([STEP, 'the-newest-step'])
    })

    it('shows the first rule a refused answer broke, and keeps the text', async () => {
      const user = userEvent.setup()
      stubInterviewService({
        read: always(WAITING),
        answer: () =>
          interviewAnswer(422, {
            detail: [
              { loc: ['body', 'text'], msg: 'An answer cannot contain text direction controls', type: 'value_error' },
              { loc: ['body', 'text'], msg: 'A second rule', type: 'value_error' },
            ],
          }),
      })
      render(<InterviewPanel />)
      await user.type(await screen.findByLabelText('Your answer'), 'Staff engineer')

      await user.click(sendButton())

      expect(await screen.findByText('An answer cannot contain text direction controls.')).toBe(alertLine())
      expect(answerBox()).toHaveValue('Staff engineer')
    })

    it('says the answer did not go through when the service does not answer, and keeps the text', async () => {
      const user = userEvent.setup()
      const fetchMock = stubInterviewService({
        read: always(WAITING),
        answer: () => interviewAnswer(500),
      })
      render(<InterviewPanel />)
      await user.type(await screen.findByLabelText('Your answer'), 'Staff engineer')

      await user.click(sendButton())

      expect(await screen.findByText(NOT_SENT)).toBe(alertLine())
      expect(callsTo(fetchMock, 'read')).toHaveLength(2)
      expect(answerBox()).toHaveValue('Staff engineer')
      expect(sendButton()).toHaveAttribute('aria-disabled', 'false')
    })

    it('says there is no interview when the backend has none, and reads it again', async () => {
      const user = userEvent.setup()
      let reads = 0
      stubInterviewService({
        read: () => {
          reads += 1
          return interviewAnswer(200, reads === 1 ? WAITING : interviewWith())
        },
        answer: () => interviewAnswer(404, { detail: NO_INTERVIEW }),
      })
      render(<InterviewPanel />)
      await user.type(await screen.findByLabelText('Your answer'), 'Staff engineer')

      await user.click(sendButton())

      expect(await screen.findByRole('button', { name: 'Start the interview' })).toBeVisible()
      expect(alertLine()).toHaveTextContent(NO_INTERVIEW)
    })
  })

  describe('while a turn runs', () => {
    const RUNNING = interviewWith({ status: 'running', entries: CONVERSATION.slice(0, 3), model_calls: 2 })

    async function mountRunning() {
      vi.useFakeTimers()
      const read = heldInterviewReply()
      const fetchMock = stubInterviewService({ read: read.reply })
      render(<InterviewPanel />)
      await act(() => vi.advanceTimersByTimeAsync(0))
      await act(() => read.finish(200, RUNNING))
      return { read, fetchMock }
    }

    it('reads again two seconds after each read answers, never while one is out', async () => {
      const { read } = await mountRunning()

      await act(() => vi.advanceTimersByTimeAsync(1_999))
      expect(read.count()).toBe(1)
      await act(() => vi.advanceTimersByTimeAsync(1))
      expect(read.count()).toBe(2)
      // Short of the read's own limit, after which it is a failed read.
      await act(() => vi.advanceTimersByTimeAsync(4_999))
      expect(read.count()).toBe(2)

      await act(() => read.finish(200, { ...RUNNING, model_calls: 3 }))
      expect(within(panel()).getByText('3 of 60 model calls used')).toBeVisible()
      await act(() => vi.advanceTimersByTimeAsync(1_999))
      expect(read.count()).toBe(2)
      await act(() => vi.advanceTimersByTimeAsync(1))
      expect(read.count()).toBe(3)
    })

    it('says it lost touch when a read fails, and goes on reading', async () => {
      const { read } = await mountRunning()
      await act(() => vi.advanceTimersByTimeAsync(2_000))

      await act(() => read.finish(500))

      expect(status()).toHaveTextContent(LOST_TOUCH)
      expect(lines()).toHaveLength(3)
      await act(() => vi.advanceTimersByTimeAsync(2_000))
      expect(read.count()).toBe(3)
      await act(() => read.finish(200, RUNNING))
      expect(status()).toHaveTextContent(TAKING_TURN)
    })

    it.each([
      ['is not read by this page', () => interviewAnswer(200, NEWER_INTERVIEW), RELOAD],
      ['is that the sign-in has ended', () => interviewAnswer(401), SIGN_IN_AGAIN],
    ])('reads no more once the answer %s, but when the page shows again', async (_what, reply, sentence) => {
      vi.useFakeTimers()
      let reads = 0
      stubInterviewService({
        read: () => {
          reads += 1
          return reads === 2 ? reply() : interviewAnswer(200, RUNNING)
        },
      })
      render(<InterviewPanel />)
      await act(() => vi.advanceTimersByTimeAsync(0))
      await act(() => vi.advanceTimersByTimeAsync(2_000))
      expect(status()).toHaveTextContent(sentence)
      expect(reads).toBe(2)

      await act(() => vi.advanceTimersByTimeAsync(60_000))
      expect(reads).toBe(2)

      showPage('visible')
      await act(() => vi.advanceTimersByTimeAsync(0))
      expect(status()).toHaveTextContent(TAKING_TURN)
      await act(() => vi.advanceTimersByTimeAsync(2_000))
      expect(reads).toBe(4)
    })

    it('stops reading once the turn ends waiting on an answer, and says the interviewer replied', async () => {
      const { read } = await mountRunning()
      await act(() => vi.advanceTimersByTimeAsync(2_000))

      await act(() =>
        read.finish(200, { ...RUNNING, status: 'waiting', question: QUESTION, step: STEP, entries: CONVERSATION }),
      )

      expect(status()).toHaveTextContent(REPLIED)
      expect(answerBox()).toHaveAttribute('aria-disabled', 'false')
      await act(() => vi.advanceTimersByTimeAsync(60_000))
      expect(read.count()).toBe(2)
      expect(vi.getTimerCount()).toBe(0)
    })

    it.each(['finished', 'stopped'] as const)('says that the interview has ended once a turn leaves it %s', async (left) => {
      const { read } = await mountRunning()
      await act(() => vi.advanceTimersByTimeAsync(2_000))

      await act(() => read.finish(200, { ...RUNNING, status: left }))

      expect(status()).toHaveTextContent(ENDED)
    })

    it('says nothing of a reply when it first reads a waiting interview, or reads it for a change', async () => {
      const fetchMock = stubInterviewService({
        read: always(interviewWith({ status: 'waiting', question: QUESTION, step: STEP, entries: CONVERSATION })),
      })
      const { rerender } = render(<InterviewPanel changes={0} />)
      expect(await screen.findByLabelText('Your answer')).toBeVisible()
      expect(status()).toHaveTextContent('')

      rerender(<InterviewPanel changes={1} />)

      await vi.waitFor(() => {
        expect(callsTo(fetchMock, 'read')).toHaveLength(2)
      })
      await act(() => Promise.resolve())
      expect(status()).toHaveTextContent('')
    })

    it('reads nothing while the page is hidden, and at once when it shows again', async () => {
      const { read } = await mountRunning()

      showPage('hidden')
      await act(() => vi.advanceTimersByTimeAsync(60_000))
      expect(read.count()).toBe(1)

      showPage('visible')
      await act(() => vi.advanceTimersByTimeAsync(0))
      expect(read.count()).toBe(2)
    })

    it('reads nothing more after a read that answers once the page is hidden', async () => {
      const { read } = await mountRunning()
      await act(() => vi.advanceTimersByTimeAsync(2_000))
      showPage('hidden')

      await act(() => read.finish(200, RUNNING))
      await act(() => vi.advanceTimersByTimeAsync(60_000))

      expect(read.count()).toBe(2)
      expect(vi.getTimerCount()).toBe(0)
    })

    it('lets a newer read, as the page shows, abort the one in flight', async () => {
      const { read, fetchMock } = await mountRunning()
      await act(() => vi.advanceTimersByTimeAsync(2_000))
      const [, inFlight] = callsTo(fetchMock, 'read')

      showPage('visible')
      await act(() => vi.advanceTimersByTimeAsync(0))

      expect(inFlight?.signal?.aborted).toBe(true)
      expect(read.count()).toBe(3)
    })

    it('aborts the read in flight and leaves no timer when the panel goes', async () => {
      const { fetchMock } = await mountRunning()
      await act(() => vi.advanceTimersByTimeAsync(2_000))
      const [, inFlight] = callsTo(fetchMock, 'read')

      cleanup()

      expect(inFlight?.signal?.aborted).toBe(true)
      expect(vi.getTimerCount()).toBe(0)
    })

    it('leaves no timer when the panel goes between reads', async () => {
      await mountRunning()
      expect(vi.getTimerCount()).toBe(1)

      cleanup()

      expect(vi.getTimerCount()).toBe(0)
    })
  })

  describe('trying a failed turn again', () => {
    const FAILED = interviewWith({
      status: 'failed',
      failure: 'rate-limited',
      entries: CONVERSATION.slice(0, 3),
      model_calls: 2,
    })

    function tryAgain(): HTMLElement {
      return screen.getByRole('button', { name: 'Try again' })
    }

    it('offers Try again for every failure code', async () => {
      stubInterviewService({ read: always({ ...FAILED, failure: 'unexpected' }) })

      render(<InterviewPanel />)

      expect(await screen.findByRole('button', { name: 'Try again' })).toBeVisible()
      expect(alertLine()).toHaveTextContent('Something went wrong on the service’s side.')
    })

    it('holds Try again while it runs, then shows the turn running with focus on the heading, and reads two seconds on', async () => {
      vi.useFakeTimers()
      const retry = heldInterviewReply()
      const fetchMock = stubInterviewService({ read: always(FAILED), retry: retry.reply })
      render(<InterviewPanel />)
      await act(() => vi.advanceTimersByTimeAsync(0))
      tryAgain().focus()

      fireEvent.click(tryAgain())
      await act(() => vi.advanceTimersByTimeAsync(0))
      expect(status()).toHaveTextContent(RETRYING)
      expect(tryAgain()).toHaveAttribute('aria-disabled', 'true')
      expect(tryAgain()).toHaveFocus()
      fireEvent.click(tryAgain())
      // Long enough for a second retry to have its token and be sent.
      await act(() => vi.advanceTimersByTimeAsync(0))
      expect(retry.count()).toBe(1)
      const [init] = callsTo(fetchMock, 'retry')
      expect(new Headers(init?.headers).get('Authorization')).toBe(`Bearer ${SESSION_TOKEN}`)

      await act(() => retry.finish(202, { ...FAILED, status: 'running', failure: null }))

      expect(heading()).toHaveFocus()
      expect(status()).toHaveTextContent(TAKING_TURN)
      expect(alertLine()).toHaveTextContent('')
      expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull()
      await act(() => vi.advanceTimersByTimeAsync(1_999))
      expect(callsTo(fetchMock, 'read')).toHaveLength(1)
      await act(() => vi.advanceTimersByTimeAsync(1))
      expect(callsTo(fetchMock, 'read')).toHaveLength(2)
    })

    it('shows the backend sentence when the retry is refused, reads again, and keeps Try again while it still failed', async () => {
      const user = userEvent.setup()
      const sentence = 'The interview needs a working Anthropic, OpenAI or Google key saved first.'
      const fetchMock = stubInterviewService({
        read: always(FAILED),
        retry: () => interviewAnswer(409, { detail: sentence }),
      })
      render(<InterviewPanel />)

      await user.click(await screen.findByRole('button', { name: 'Try again' }))

      expect(await screen.findByText(sentence)).toBe(alertLine())
      await vi.waitFor(() => {
        expect(callsTo(fetchMock, 'read')).toHaveLength(2)
      })
      await act(() => new Promise((resolve) => setTimeout(resolve, 0)))
      expect(alertLine()).toHaveTextContent(sentence)
      expect(tryAgain()).toHaveAttribute('aria-disabled', 'false')
      expect(tryAgain()).toHaveFocus()
    })

    it('shows the backend sentence when there is nothing to retry, and reads the question it waits on', async () => {
      const user = userEvent.setup()
      const sentence = 'The interview has not failed, so there is nothing to retry'
      let reads = 0
      const fetchMock = stubInterviewService({
        read: () => {
          reads += 1
          return interviewAnswer(
            200,
            reads === 1 ? FAILED : interviewWith({ status: 'waiting', question: QUESTION, step: STEP, entries: CONVERSATION }),
          )
        },
        retry: () => interviewAnswer(409, { detail: sentence }),
      })
      render(<InterviewPanel />)

      await user.click(await screen.findByRole('button', { name: 'Try again' }))

      expect(await screen.findByLabelText('Your answer')).toBeVisible()
      expect(alertLine()).toHaveTextContent(sentence)
      expect(callsTo(fetchMock, 'read')).toHaveLength(2)
      expect(screen.queryByRole('button', { name: 'Try again' })).toBeNull()
      expect(heading()).toHaveFocus()
    })

    it('says the retry did not go through when it could not be sent', async () => {
      const user = userEvent.setup()
      const fetchMock = stubInterviewService({ read: always(FAILED) })
      render(<InterviewPanel />)
      const again = await screen.findByRole('button', { name: 'Try again' })
      clerk.getToken.mockRejectedValue(new Error('no session'))

      await user.click(again)

      expect(await screen.findByText(NOT_RETRIED)).toBe(alertLine())
      expect(callsTo(fetchMock, 'retry')).toHaveLength(0)
      expect(tryAgain()).toHaveAttribute('aria-disabled', 'false')
    })

    // The turn may have been tried and have failed in the same way.
    it('cannot tell whether the turn was tried when the interview stands as it did', async () => {
      const user = userEvent.setup()
      const fetchMock = stubInterviewService({
        read: always(FAILED),
        retry: () => interviewAnswer(500),
      })
      render(<InterviewPanel />)

      await user.click(await screen.findByRole('button', { name: 'Try again' }))

      expect(await screen.findByText(RETRY_UNSURE)).toBe(alertLine())
      expect(callsTo(fetchMock, 'read')).toHaveLength(2)
      expect(tryAgain()).toHaveAttribute('aria-disabled', 'false')
    })

    it('says there is no interview when the backend has none, and reads it again', async () => {
      const user = userEvent.setup()
      let reads = 0
      stubInterviewService({
        read: () => {
          reads += 1
          return interviewAnswer(200, reads === 1 ? FAILED : interviewWith())
        },
        retry: () => interviewAnswer(404, { detail: NO_INTERVIEW }),
      })
      render(<InterviewPanel />)

      await user.click(await screen.findByRole('button', { name: 'Try again' }))

      expect(await screen.findByRole('button', { name: 'Start the interview' })).toBeVisible()
      expect(alertLine()).toHaveTextContent(NO_INTERVIEW)
    })
  })

  describe('deleting the conversation', () => {
    const FINISHED_INTERVIEW = interviewWith({
      status: 'finished',
      entries: CONVERSATION,
      model_calls: 14,
    })

    function deleteButton(): HTMLElement {
      return screen.getByRole('button', { name: 'Delete the conversation' })
    }

    function deleteIt(): HTMLElement {
      return screen.getByRole('button', { name: 'Delete it' })
    }

    function keepIt(): HTMLElement {
      return screen.getByRole('button', { name: 'Keep it' })
    }

    it.each([
      interviewWith({ status: 'waiting', question: QUESTION, step: STEP, entries: CONVERSATION }),
      interviewWith({ status: 'failed', failure: 'cut-off', entries: CONVERSATION }),
      FINISHED_INTERVIEW,
      interviewWith({ status: 'stopped', entries: CONVERSATION }),
    ])('offers the delete while the interview is $status', async (interview) => {
      stubInterviewService({ read: always(interview) })

      render(<InterviewPanel />)

      expect(await screen.findByRole('button', { name: 'Delete the conversation' })).toBeVisible()
    })

    it.each([interviewWith(), interviewWith({ status: 'running', entries: CONVERSATION })])(
      'offers no delete while the interview is $status',
      async (interview) => {
        stubInterviewService({ read: always(interview) })

        render(<InterviewPanel />)

        await vi.waitFor(() => {
          expect(status()).not.toHaveTextContent(LOADING)
        })
        expect(screen.queryByRole('button', { name: 'Delete the conversation' })).toBeNull()
      },
    )

    it('asks first, with focus on Keep it, and Keep it goes back with focus on the delete', async () => {
      const user = userEvent.setup()
      const fetchMock = stubInterviewService({ read: always(FINISHED_INTERVIEW) })
      render(<InterviewPanel />)

      await user.click(await screen.findByRole('button', { name: 'Delete the conversation' }))

      expect(screen.getByText(CONFIRM)).toBeVisible()
      expect(keepIt()).toHaveFocus()
      expect(deleteIt()).toBeVisible()
      expect(screen.queryByRole('button', { name: 'Delete the conversation' })).toBeNull()

      await user.click(keepIt())

      expect(deleteButton()).toHaveFocus()
      expect(screen.queryByText(CONFIRM)).toBeNull()
      expect(callsTo(fetchMock, 'remove')).toHaveLength(0)
    })

    it('deletes with the token, holds Delete it while it runs, then reads as not started with focus on the heading', async () => {
      const user = userEvent.setup()
      const remove = heldInterviewReply()
      let reads = 0
      const fetchMock = stubInterviewService({
        read: () => {
          reads += 1
          return interviewAnswer(200, reads === 1 ? FINISHED_INTERVIEW : interviewWith())
        },
        remove: remove.reply,
      })
      render(<InterviewPanel />)
      await user.click(await screen.findByRole('button', { name: 'Delete the conversation' }))

      await user.click(deleteIt())

      expect(status()).toHaveTextContent(DELETING)
      expect(deleteIt()).toHaveAttribute('aria-disabled', 'true')
      expect(deleteIt()).toHaveFocus()
      await user.click(deleteIt())
      expect(remove.count()).toBe(1)
      const [init] = callsTo(fetchMock, 'remove')
      expect(new Headers(init?.headers).get('Authorization')).toBe(`Bearer ${SESSION_TOKEN}`)

      await act(() => remove.finish(204))

      expect(await screen.findByText(INTRODUCTION)).toBeVisible()
      expect(heading()).toHaveFocus()
      expect(status()).toHaveTextContent('')
      expect(within(panel()).queryByRole('list', { name: 'Conversation' })).toBeNull()
      expect(within(panel()).queryByText(/model calls used/)).toBeNull()
    })

    it('holds Keep it while the delete runs, and lets the keyboard stay on it', async () => {
      const user = userEvent.setup()
      const remove = heldInterviewReply()
      stubInterviewService({ read: always(FINISHED_INTERVIEW), remove: remove.reply })
      render(<InterviewPanel />)
      await user.click(await screen.findByRole('button', { name: 'Delete the conversation' }))
      await user.click(deleteIt())

      await user.tab()

      expect(keepIt()).toHaveFocus()
      expect(keepIt()).toHaveAttribute('aria-disabled', 'true')
      await user.keyboard('{Enter}')
      expect(screen.getByText(CONFIRM)).toBeVisible()
      expect(keepIt()).toHaveFocus()

      await act(() => remove.finish(500))

      expect(keepIt()).toHaveAttribute('aria-disabled', 'false')
      expect(keepIt()).toHaveFocus()
    })

    it('holds Delete the conversation while a failed turn is tried again, and lets the keyboard stay on it', async () => {
      const user = userEvent.setup()
      const retry = heldInterviewReply()
      stubInterviewService({
        read: always(interviewWith({ status: 'failed', failure: 'cut-off', entries: CONVERSATION })),
        retry: retry.reply,
      })
      render(<InterviewPanel />)
      await user.click(await screen.findByRole('button', { name: 'Try again' }))

      await user.tab()

      expect(deleteButton()).toHaveFocus()
      expect(deleteButton()).toHaveAttribute('aria-disabled', 'true')
      await user.keyboard('{Enter}')
      expect(screen.queryByText(CONFIRM)).toBeNull()

      await act(() => retry.finish(500))

      expect(deleteButton()).toHaveAttribute('aria-disabled', 'false')
      expect(deleteButton()).toHaveFocus()
    })

    it('says the interview could not load when the read after the delete fails, focus on the heading', async () => {
      const user = userEvent.setup()
      let reads = 0
      stubInterviewService({
        read: () => {
          reads += 1
          return reads === 1 ? interviewAnswer(200, FINISHED_INTERVIEW) : interviewAnswer(500)
        },
        remove: () => interviewAnswer(204),
      })
      render(<InterviewPanel />)
      await user.click(await screen.findByRole('button', { name: 'Delete the conversation' }))

      await user.click(deleteIt())

      expect(await screen.findByText(NOT_LOADED)).toBe(alertLine())
      expect(heading()).toHaveFocus()
    })

    it('puts focus on the heading after the delete when a start still needs something', async () => {
      const user = userEvent.setup()
      let reads = 0
      stubInterviewService({
        read: () => {
          reads += 1
          return interviewAnswer(
            200,
            reads === 1 ? FINISHED_INTERVIEW : interviewWith({ missing: ['working-key'] }),
          )
        },
        remove: () => interviewAnswer(204),
      })
      render(<InterviewPanel />)
      await user.click(await screen.findByRole('button', { name: 'Delete the conversation' }))

      await user.click(deleteIt())

      expect(await screen.findByText(NEEDS_KEY)).toBeVisible()
      expect(heading()).toHaveFocus()
    })

    it('shows the backend sentence when the delete is refused, and reads the turn that holds it', async () => {
      const user = userEvent.setup()
      const sentence = 'The interview is taking its turn; wait for it to finish.'
      const read = heldInterviewReply()
      const fetchMock = stubInterviewService({
        read: read.reply,
        remove: () => interviewAnswer(409, { detail: sentence }),
      })
      render(<InterviewPanel />)
      await vi.waitFor(() => {
        expect(read.count()).toBe(1)
      })
      await act(() => read.finish(200, FINISHED_INTERVIEW))
      await user.click(screen.getByRole('button', { name: 'Delete the conversation' }))

      await user.click(deleteIt())

      expect(await screen.findByText(sentence)).toBe(alertLine())
      expect(deleteButton()).toHaveFocus()
      expect(screen.queryByText(CONFIRM)).toBeNull()
      await vi.waitFor(() => {
        expect(read.count()).toBe(2)
      })
      await act(() => read.finish(200, interviewWith({ status: 'running', entries: CONVERSATION })))
      expect(status()).toHaveTextContent(TAKING_TURN)
      expect(alertLine()).toHaveTextContent(sentence)
      expect(callsTo(fetchMock, 'read')).toHaveLength(2)
      expect(screen.queryByRole('button', { name: 'Delete the conversation' })).toBeNull()
      expect(heading()).toHaveFocus()
    })

    it('says there is no interview when the backend has none, and reads it again, focus on the heading', async () => {
      const user = userEvent.setup()
      const read = heldInterviewReply()
      stubInterviewService({
        read: read.reply,
        remove: () => interviewAnswer(404, { detail: NO_INTERVIEW }),
      })
      render(<InterviewPanel />)
      await vi.waitFor(() => {
        expect(read.count()).toBe(1)
      })
      await act(() => read.finish(200, FINISHED_INTERVIEW))
      await user.click(screen.getByRole('button', { name: 'Delete the conversation' }))

      await user.click(deleteIt())

      // The confirm step has closed, taking Delete it, and the read is out.
      await vi.waitFor(() => {
        expect(read.count()).toBe(2)
      })
      expect(screen.queryByText(CONFIRM)).toBeNull()
      expect(heading()).toHaveFocus()
      await act(() => read.finish(200, interviewWith()))
      expect(startButton()).toBeVisible()
      expect(alertLine()).toHaveTextContent(NO_INTERVIEW)
      expect(heading()).toHaveFocus()
    })

    it.each([
      [
        'got no answer',
        () => Promise.reject(new TypeError('Failed to fetch')),
        'Could not tell whether the conversation was deleted. Try again: it is safe to press twice.',
      ],
      ['was made, and what is left could not be read', () => interviewAnswer(204), NOT_LOADED],
    ])('says no more that the interview has ended once a delete %s', async (_what, remove, sentence) => {
      vi.useFakeTimers()
      let reads = 0
      stubInterviewService({
        read: () => {
          reads += 1
          if (reads > 2) {
            return interviewAnswer(500)
          }
          return interviewAnswer(200, { ...FINISHED_INTERVIEW, status: reads === 1 ? 'running' : 'finished' })
        },
        remove,
      })
      render(<InterviewPanel />)
      await act(() => vi.advanceTimersByTimeAsync(0))
      await act(() => vi.advanceTimersByTimeAsync(2_000))
      expect(status()).toHaveTextContent(ENDED)

      fireEvent.click(deleteButton())
      fireEvent.click(deleteIt())
      await act(() => vi.advanceTimersByTimeAsync(0))
      await act(() => vi.advanceTimersByTimeAsync(6_000))

      expect(alertLine()).toHaveTextContent(sentence)
      expect(status()).toBeEmptyDOMElement()
    })

    it('leaves focus where the person has moved it outside the panel while the delete ran', async () => {
      const user = userEvent.setup()
      const remove = heldInterviewReply()
      let reads = 0
      stubInterviewService({
        read: () => {
          reads += 1
          return interviewAnswer(200, reads === 1 ? FINISHED_INTERVIEW : interviewWith())
        },
        remove: remove.reply,
      })
      render(
        <>
          <InterviewPanel />
          <input aria-label="Words" />
        </>,
      )
      await user.click(await screen.findByRole('button', { name: 'Delete the conversation' }))
      await user.click(deleteIt())
      const words = screen.getByRole('textbox', { name: 'Words' })
      await user.type(words, 'mark')

      await act(() => remove.finish(204))

      expect(await screen.findByText(INTRODUCTION)).toBeVisible()
      expect(words).toHaveFocus()
    })

    it('says the delete did not go through when the service does not answer, and keeps the question open', async () => {
      const user = userEvent.setup()
      stubInterviewService({
        read: always(FINISHED_INTERVIEW),
        remove: () => interviewAnswer(500),
      })
      render(<InterviewPanel />)
      await user.click(await screen.findByRole('button', { name: 'Delete the conversation' }))

      await user.click(deleteIt())

      expect(await screen.findByText(NOT_DELETED)).toBe(alertLine())
      expect(deleteIt()).toHaveAttribute('aria-disabled', 'false')
      expect(deleteIt()).toHaveFocus()
      expect(lines()).toHaveLength(CONVERSATION.length)
    })
  })

  describe('a request that got no answer', () => {
    const waiting = interviewWith({
      status: 'waiting',
      question: QUESTION,
      step: STEP,
      entries: CONVERSATION,
      model_calls: 2,
    })
    const said = 'Staff engineer'
    const withAnswer: InterviewBody['entries'] = [
      ...CONVERSATION,
      { kind: 'person', text: said },
    ]
    const running = interviewWith({ status: 'running', entries: CONVERSATION, model_calls: 2 })
    const next = 'And where would you like to work?'
    // The same question, answered from another page.
    const gone: InterviewBody = {
      ...waiting,
      question: next,
      step: 'a-later-step',
      entries: [
        ...CONVERSATION,
        { kind: 'person', text: 'Something else' },
        { kind: 'interviewer', text: next },
      ],
    }

    /** The service reading `first`, then `later` for good, or nothing readable. */
    function readsThen(first: InterviewBody, later: InterviewBody | null) {
      let reads = 0
      return () => {
        reads += 1
        if (reads === 1) {
          return interviewAnswer(200, first)
        }
        return later === null ? interviewAnswer(500) : interviewAnswer(200, later)
      }
    }

    async function answerLost(
      now: InterviewBody | null,
      onTurnEnded = vi.fn(),
      deleted: InterviewBody | null = null,
      typed = said,
    ) {
      const user = userEvent.setup()
      const held = readsThen(waiting, now)
      let gone = false
      const fetchMock = stubInterviewService({
        read: () => (gone && deleted !== null ? interviewAnswer(200, deleted) : held()),
        answer: () => interviewAnswer(500),
        remove: () => {
          gone = true
          return interviewAnswer(204)
        },
      })
      render(<InterviewPanel onTurnEnded={onTurnEnded} />)
      await user.type(await screen.findByLabelText('Your answer'), typed)
      await user.click(sendButton())
      await vi.waitFor(() => {
        expect(callsTo(fetchMock, 'read').length).toBeGreaterThan(1)
      })
    }

    it.each([
      { as: 'word for word', typed: said },
      { as: 'without the spaces it was typed with', typed: `  ${said} ` },
    ])('goes on with an answer that the running turn holds, $as', async ({ typed }) => {
      await answerLost({ ...running, entries: withAnswer }, undefined, null, typed)

      await vi.waitFor(() => {
        expect(status()).toHaveTextContent(TAKING_TURN)
      })
      expect(answerBox()).toHaveValue('')
      expect(alertLine()).toHaveTextContent('')
      expect(lines()).toHaveLength(withAnswer.length)
      expect(lines().at(-1)).toContain(said)
    })

    describe('while a turn runs without the answer', () => {
      // The answer lost, and then each reading of `later` in turn, two seconds apart.
      async function readsInTurn(...later: InterviewBody[]) {
        vi.useFakeTimers()
        const replies = [waiting, ...later]
        const onTurnEnded = vi.fn()
        stubInterviewService({
          read: () => {
            const now = replies.length > 1 ? replies.shift() : replies[0]
            return interviewAnswer(200, now)
          },
          answer: () => interviewAnswer(500),
          retry: () => interviewAnswer(202, running),
        })
        render(<InterviewPanel onTurnEnded={onTurnEnded} />)
        await act(() => vi.advanceTimersByTimeAsync(0))
        fireEvent.change(answerBox(), { target: { value: said } })
        sendButton().focus()
        fireEvent.click(sendButton())
        await act(() => vi.advanceTimersByTimeAsync(0))
      }
      const nextReading = () => act(() => vi.advanceTimersByTimeAsync(2_000))

      it('keeps the answer in the held box, unsaid, and empties it once the turn holds it', async () => {
        await readsInTurn(running, running, { ...running, entries: withAnswer })

        for (const reading of [1, 2]) {
          expect(status(), `reading ${reading}`).toHaveTextContent(TAKING_TURN)
          expect(answerBox()).toHaveValue(said)
          expect(sendButton()).toHaveAttribute('aria-disabled', 'true')
          expect(sendButton()).toHaveFocus()
          expect(lines()).toHaveLength(CONVERSATION.length)
          expect(alertLine()).toHaveTextContent('')
          await nextReading()
        }

        expect(answerBox()).toHaveValue('')
        expect(lines()).toHaveLength(withAnswer.length)
        expect(sendButton()).toHaveFocus()
      })

      it('gives the answer back when the turn was that of another one', async () => {
        await readsInTurn(running, gone)
        await nextReading()

        expect(alertLine()).toHaveTextContent(GONE_ON)
        expect(answerBox()).toHaveValue(said)
        expect(sendButton()).toHaveAttribute('aria-disabled', 'false')
        expect(lines()).toHaveLength(gone.entries.length)
      })

      it('says that the answer was not sent when the turn ended the interview without it', async () => {
        await readsInTurn(running, { ...gone, status: 'finished', question: null, step: null })
        await nextReading()

        expect(alertLine()).toHaveTextContent(GONE_ON)
        expect(screen.getByText(FINISHED)).toBeVisible()
      })

      it.each([
        { holding: 'the answer', now: { ...running, entries: withAnswer }, left: '' },
        { holding: 'another', now: gone, left: said },
      ])('leaves it open while the turn has failed, until a retry holds $holding', async ({ now, left }) => {
        const failedTurn = interviewWith({ status: 'failed', failure: 'cut-off', entries: CONVERSATION })
        const after: InterviewBody = { ...gone, entries: [...now.entries, { kind: 'interviewer', text: next }] }
        await readsInTurn(running, failedTurn, now, after)
        await nextReading()
        expect(alertLine()).toHaveTextContent(failureSentence('cut-off', null))

        fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
        await act(() => vi.advanceTimersByTimeAsync(0))
        await nextReading()
        await nextReading()

        expect(answerBox()).toHaveValue(left)
        expect(alertLine()).toHaveTextContent(left === '' ? /^$/ : GONE_ON)
      })
    })

    it('says nothing of an answer whose interview was deleted since', async () => {
      const failedTurn = interviewWith({ status: 'failed', failure: 'cut-off', entries: CONVERSATION })
      await answerLost(failedTurn, vi.fn(), interviewWith())
      const user = userEvent.setup()
      await user.click(await screen.findByRole('button', { name: 'Delete the conversation' }))
      await user.click(screen.getByRole('button', { name: 'Delete it' }))

      expect(await screen.findByText(INTRODUCTION)).toBeVisible()
      expect(alertLine()).toHaveTextContent(/^$/)
    })

    it.each([
      { other: 'another one', text: 'Something else' },
      { other: 'the same words spaced otherwise', text: 'Staff  engineer' },
    ])('gives the answer back when the interview went on with $other', async ({ text }) => {
      await answerLost({
        ...gone,
        entries: [
          ...CONVERSATION,
          { kind: 'person', text },
          { kind: 'interviewer', text: next },
        ],
      })

      expect(await screen.findByText(GONE_ON)).toBe(alertLine())
      expect(answerBox()).toHaveValue(said)
      expect(sendButton()).toHaveAttribute('aria-disabled', 'false')
      expect(lines()).toHaveLength(gone.entries.length)
    })

    it.each([
      { whose: 'in an earlier answer', before: withAnswer, now: withAnswer },
      {
        whose: 'of the interviewer',
        before: CONVERSATION,
        now: [...CONVERSATION, { kind: 'interviewer' as const, text: said }],
      },
    ])('does not take the same words $whose for the answer', async ({ before, now }) => {
      const user = userEvent.setup()
      stubInterviewService({
        read: readsThen({ ...waiting, entries: before }, { ...running, entries: now }),
        answer: () => interviewAnswer(500),
      })
      render(<InterviewPanel />)
      await user.type(await screen.findByLabelText('Your answer'), said)
      await user.click(sendButton())

      await vi.waitFor(() => {
        expect(status()).toHaveTextContent(TAKING_TURN)
      })
      expect(answerBox()).toHaveValue(said)
    })

    it('empties the box for the next question when the turn has ended by then', async () => {
      const onTurnEnded = vi.fn()
      await answerLost(
        {
          ...waiting,
          question: next,
          step: 'a-later-step',
          entries: [...withAnswer, { kind: 'interviewer', text: next }],
        },
        onTurnEnded,
      )

      await vi.waitFor(() => {
        expect(lines().at(-1)).toContain(next)
      })
      expect(answerBox()).toHaveValue('')
      expect(alertLine()).toHaveTextContent('')
      expect(status()).toHaveTextContent(REPLIED)
      expect(onTurnEnded.mock.calls).toEqual([[null]])
    })

    it('keeps the answer and cannot tell whether it was sent when the read fails too', async () => {
      await answerLost(null)

      expect(
        await screen.findByText(
          'Could not tell whether your answer was sent. Send it again: it is safe to press twice.',
        ),
      ).toBe(alertLine())
      expect(answerBox()).toHaveValue(said)
      expect(sendButton()).toHaveAttribute('aria-disabled', 'false')
    })

    describe('sent again, and refused since the first was taken', () => {
      const answered: InterviewBody = {
        ...waiting,
        question: next,
        step: 'a-later-step',
        entries: [...withAnswer, { kind: 'interviewer', text: next }],
      }

      // The answer and the read after it lost, then the answer refused, and each
      // reading of `later` in turn.
      async function sentAgain(refusal: string, ...later: (InterviewBody | null)[]) {
        vi.useFakeTimers()
        const replies = [waiting, null, ...later]
        let answers = 0
        const onTurnEnded = vi.fn()
        const fetchMock = stubInterviewService({
          read: () => {
            const now = replies.length > 1 ? replies.shift() : replies[0]
            return now ? interviewAnswer(200, now) : interviewAnswer(500)
          },
          answer: () => {
            answers += 1
            return answers === 1 ? interviewAnswer(500) : interviewAnswer(409, { detail: refusal })
          },
        })
        const { rerender } = render(<InterviewPanel changes={0} onTurnEnded={onTurnEnded} />)
        await act(() => vi.advanceTimersByTimeAsync(0))
        fireEvent.change(answerBox(), { target: { value: said } })
        for (let press = 0; press < 2; press += 1) {
          sendButton().focus()
          fireEvent.click(sendButton())
          await act(() => vi.advanceTimersByTimeAsync(0))
        }
        const change = () => {
          rerender(<InterviewPanel changes={1} onTurnEnded={onTurnEnded} />)
          return act(() => vi.advanceTimersByTimeAsync(0))
        }
        return { fetchMock, onTurnEnded, change }
      }

      it('empties the box for the next question, and asks for no other press', async () => {
        const { fetchMock, onTurnEnded } = await sentAgain(CHANGED, answered)

        expect(lines().at(-1)).toContain(next)
        expect(answerBox()).toHaveValue('')
        expect(alertLine()).toHaveTextContent(/^$/)
        expect(status()).toHaveTextContent(REPLIED)
        expect(onTurnEnded.mock.calls).toEqual([[null]])
        fireEvent.click(sendButton())
        expect(callsTo(fetchMock, 'answer')).toHaveLength(2)
      })

      it('empties it once the turn that runs holds the answer', async () => {
        const { onTurnEnded } = await sentAgain(
          'The interview is taking its turn; wait for it to finish.',
          running,
          { ...running, entries: withAnswer },
          answered,
        )
        await act(() => vi.advanceTimersByTimeAsync(2_000))
        await act(() => vi.advanceTimersByTimeAsync(2_000))

        expect(answerBox()).toHaveValue('')
        expect(alertLine()).toHaveTextContent(/^$/)
        expect(onTurnEnded.mock.calls).toEqual([[null]])
      })

      it('keeps what was typed over the answer before a read shows that it was taken', async () => {
        const { change } = await sentAgain(CHANGED, null, answered)
        fireEvent.change(answerBox(), { target: { value: `${said}, or a lead` } })

        await change()

        expect(lines().at(-1)).toContain(next)
        expect(answerBox()).toHaveValue(`${said}, or a lead`)
      })
    })

    it('goes on with a start the service took', async () => {
      const user = userEvent.setup()
      stubInterviewService({
        read: readsThen(interviewWith(), interviewWith({ status: 'running' })),
        start: () => interviewAnswer(500),
      })
      render(<InterviewPanel />)

      await user.click(await screen.findByRole('button', { name: 'Start the interview' }))

      await vi.waitFor(() => {
        expect(status()).toHaveTextContent(TAKING_TURN)
      })
      expect(alertLine()).toHaveTextContent('')
      expect(heading()).toHaveFocus()
    })

    it.each([
      { found: 'running', now: running, says: '' },
      {
        found: 'failed for another reason',
        now: interviewWith({ status: 'failed', failure: 'no-credit', entries: CONVERSATION, model_calls: 2 }),
        says: failureSentence('no-credit', null),
      },
      {
        found: 'failed in the same way, one call later',
        now: interviewWith({ status: 'failed', failure: 'cut-off', entries: CONVERSATION, model_calls: 3 }),
        says: failureSentence('cut-off', null),
      },
    ])('goes on with a retry the service took: $found', async ({ now, says }) => {
      const user = userEvent.setup()
      const before = interviewWith({
        status: 'failed',
        failure: 'cut-off',
        entries: CONVERSATION,
        model_calls: 2,
      })
      const fetchMock = stubInterviewService({
        read: readsThen(before, now),
        retry: () => interviewAnswer(500),
      })
      render(<InterviewPanel />)

      await user.click(await screen.findByRole('button', { name: 'Try again' }))

      await vi.waitFor(() => {
        expect(callsTo(fetchMock, 'read').length).toBeGreaterThan(1)
        expect(status()).toHaveTextContent(now.status === 'running' ? TAKING_TURN : /^$/)
      })
      expect(alertLine().textContent).toBe(says)
      expect(screen.getByText(`${now.model_calls} of 60 model calls used`)).toBeVisible()
    })

    it('goes on with a delete the service made', async () => {
      const user = userEvent.setup()
      stubInterviewService({
        read: readsThen(waiting, interviewWith()),
        remove: () => interviewAnswer(500),
      })
      render(<InterviewPanel />)
      await user.click(await screen.findByRole('button', { name: 'Delete the conversation' }))

      await user.click(screen.getByRole('button', { name: 'Delete it' }))

      expect(await screen.findByText(INTRODUCTION)).toBeVisible()
      expect(heading()).toHaveFocus()
      expect(alertLine()).toHaveTextContent('')
    })

    it.each([
      {
        made: 'a start',
        first: interviewWith(),
        press: ['Start the interview'],
        says: 'Could not tell whether the interview started. Try again: it is safe to press twice.',
      },
      {
        made: 'a retry',
        first: interviewWith({ status: 'failed', failure: 'cut-off', entries: CONVERSATION }),
        press: ['Try again'],
        says: RETRY_UNSURE,
      },
      {
        made: 'a delete',
        first: waiting,
        press: ['Delete the conversation', 'Delete it'],
        says: 'Could not tell whether the conversation was deleted. Try again: it is safe to press twice.',
      },
    ])('cannot tell what came of $made when the read fails too', async ({ first, press, says }) => {
      const user = userEvent.setup()
      const lost = () => interviewAnswer(500)
      stubInterviewService({ read: readsThen(first, null), start: lost, retry: lost, remove: lost })
      render(<InterviewPanel />)

      for (const name of press) {
        await user.click(await screen.findByRole('button', { name }))
      }

      expect(await screen.findByText(says)).toBe(alertLine())
      expect(screen.getByRole('button', { name: press.at(-1) })).toHaveAttribute(
        'aria-disabled',
        'false',
      )
    })
  })

  describe('when the page says the key or the resume changed', () => {
    it('reads again for each change, and not for a render that changes nothing', async () => {
      let reads = 0
      const fetchMock = stubInterviewService({
        read: () => {
          reads += 1
          return interviewAnswer(200, interviewWith({ missing: reads === 1 ? ['working-key'] : [] }))
        },
      })
      const { rerender } = render(<InterviewPanel changes={0} />)
      expect(await screen.findByText(NEEDS_KEY)).toBeVisible()

      rerender(<InterviewPanel changes={0} />)
      expect(callsTo(fetchMock, 'read')).toHaveLength(1)
      rerender(<InterviewPanel changes={1} />)

      expect(await screen.findByText(INTRODUCTION)).toBeVisible()
      expect(screen.queryByText(NEEDS_KEY)).toBeNull()
      expect(callsTo(fetchMock, 'read')).toHaveLength(2)
    })

    it('drops the first read for the newer one when a change comes while it is out', async () => {
      const read = heldInterviewReply()
      const fetchMock = stubInterviewService({ read: read.reply })
      const { rerender } = render(<InterviewPanel changes={0} />)
      await vi.waitFor(() => {
        expect(read.count()).toBe(1)
      })

      rerender(<InterviewPanel changes={1} />)

      await vi.waitFor(() => {
        expect(read.count()).toBe(2)
      })
      const [first, second] = callsTo(fetchMock, 'read')
      expect(first?.signal?.aborted).toBe(true)
      expect(second?.signal?.aborted).toBe(false)
      await act(() => read.finish(200, interviewWith()))
      expect(screen.getByText(INTRODUCTION)).toBeVisible()
    })

    it('shows the interview once a change reads it, after a first read that failed', async () => {
      let reads = 0
      stubInterviewService({
        read: () => {
          reads += 1
          return reads === 1 ? interviewAnswer(500) : interviewAnswer(200, interviewWith())
        },
      })
      const { rerender } = render(<InterviewPanel changes={0} />)
      expect(await screen.findByText(NOT_LOADED)).toBe(alertLine())

      rerender(<InterviewPanel changes={1} />)

      expect(await screen.findByText(INTRODUCTION)).toBeVisible()
      expect(alertLine()).toHaveTextContent('')
    })

    it('keeps what is shown when the read for a change fails', async () => {
      let reads = 0
      const fetchMock = stubInterviewService({
        read: () => {
          reads += 1
          return reads === 1 ? interviewAnswer(200, interviewWith({ missing: ['working-key'] })) : interviewAnswer(500)
        },
      })
      const { rerender } = render(<InterviewPanel changes={0} />)
      expect(await screen.findByText(NEEDS_KEY)).toBeVisible()

      rerender(<InterviewPanel changes={1} />)

      await vi.waitFor(() => {
        expect(callsTo(fetchMock, 'read')).toHaveLength(2)
      })
      await act(() => Promise.resolve())
      expect(screen.getByText(NEEDS_KEY)).toBeVisible()
      expect(alertLine()).toHaveTextContent('')
    })

    // Each request the person makes: the interview it is made on, the
    // backend's acceptance of it and what the page then shows, and a refusal
    // with the interview a read then finds.
    type Request = {
      made: string
      before: InterviewBody
      route: 'start' | 'answer' | 'retry' | 'remove'
      accepted: { status: 202; body: InterviewBody } | { status: 204 }
      make: () => void
      after: () => void
      refusal: string
      refused: InterviewBody
    }

    const TURN_RUNNING = interviewWith({ status: 'running', entries: CONVERSATION.slice(0, 3) })

    const REQUESTS: Request[] = [
      {
        made: 'a start',
        before: interviewWith(),
        route: 'start',
        accepted: { status: 202, body: interviewWith({ status: 'running' }) },
        make: () => {
          fireEvent.click(screen.getByRole('button', { name: 'Start the interview' }))
        },
        after: () => {
          expect(status()).toHaveTextContent(TAKING_TURN)
        },
        refusal: ALREADY_STARTED,
        refused: TURN_RUNNING,
      },
      {
        made: 'an answer',
        before: interviewWith({ status: 'waiting', entries: CONVERSATION, question: QUESTION, step: STEP }),
        route: 'answer',
        accepted: {
          status: 202,
          body: interviewWith({
            status: 'running',
            entries: [...CONVERSATION, { kind: 'person', text: 'Staff roles' }],
          }),
        },
        make: () => {
          fireEvent.change(answerBox(), { target: { value: 'Staff roles' } })
          fireEvent.click(sendButton())
        },
        after: () => {
          expect(status()).toHaveTextContent(TAKING_TURN)
        },
        refusal: 'The interview is not waiting on an answer.',
        refused: interviewWith({ status: 'finished', entries: CONVERSATION }),
      },
      {
        made: 'a retry',
        before: interviewWith({ status: 'failed', entries: CONVERSATION.slice(0, 3) }),
        route: 'retry',
        accepted: { status: 202, body: TURN_RUNNING },
        make: () => {
          fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
        },
        after: () => {
          expect(status()).toHaveTextContent(TAKING_TURN)
        },
        refusal: 'The interview has not failed, so there is nothing to retry',
        refused: interviewWith({ status: 'waiting', entries: CONVERSATION, question: QUESTION, step: STEP }),
      },
      {
        made: 'a delete',
        before: interviewWith({ status: 'finished', entries: CONVERSATION.slice(0, 4) }),
        route: 'remove',
        accepted: { status: 204 },
        make: () => {
          fireEvent.click(screen.getByRole('button', { name: 'Delete the conversation' }))
          fireEvent.click(screen.getByRole('button', { name: 'Delete it' }))
        },
        after: () => {
          expect(startButton()).toBeVisible()
          expect(screen.queryByText(FINISHED)).toBeNull()
        },
        refusal: 'The interview is taking its turn; wait for it to finish.',
        refused: TURN_RUNNING,
      },
    ]

    // Each read held until the test answers it by its place in line.
    function heldReads() {
      const pending: ((response: Response) => void)[] = []
      return {
        reply: () =>
          new Promise<Response>((resolve) => {
            pending.push(resolve)
          }),
        count: () => pending.length,
        answer: async (index: number, body: InterviewBody) => {
          pending[index]?.(await interviewAnswer(200, body))
        },
      }
    }

    // The panel loaded with what the request is made on, its reads and the
    // request held.
    async function madeOn(request: Request) {
      const reads = heldReads()
      const held = heldInterviewReply()
      const fetchMock = stubInterviewService({ read: reads.reply, [request.route]: held.reply })
      const { rerender } = render(<InterviewPanel changes={0} />)
      await vi.waitFor(() => {
        expect(reads.count()).toBe(1)
      })
      await act(() => reads.answer(0, request.before))
      return { reads, held, fetchMock, rerender }
    }

    async function sent(held: ReturnType<typeof heldInterviewReply>): Promise<void> {
      await vi.waitFor(() => {
        expect(held.count()).toBe(1)
      })
    }

    async function accept(
      held: ReturnType<typeof heldInterviewReply>,
      accepted: Request['accepted'],
    ): Promise<void> {
      await act(() =>
        accepted.status === 204 ? held.finish(204) : held.finish(202, accepted.body),
      )
    }

    // Every answer and render the last step started has run.
    async function settled(): Promise<void> {
      await act(() => new Promise((resolve) => setTimeout(resolve, 0)))
    }

    it.each(REQUESTS)(
      'drops the read for a change once the person sends $made, so its answer stands',
      async (request) => {
        const { reads, held, fetchMock, rerender } = await madeOn(request)
        rerender(<InterviewPanel changes={1} />)
        await vi.waitFor(() => {
          expect(reads.count()).toBe(2)
        })

        request.make()
        await sent(held)
        await accept(held, request.accepted)
        if (request.route === 'remove') {
          await vi.waitFor(() => {
            expect(reads.count()).toBe(3)
          })
          await act(() => reads.answer(2, interviewWith()))
        }
        // The read for the change answers last, with what was true before.
        await act(() => reads.answer(1, request.before))

        request.after()
        expect(callsTo(fetchMock, 'read')[1]?.signal?.aborted).toBe(true)
      },
    )

    it.each(REQUESTS)(
      'reads nothing for a change that comes while $made is out, and nothing more once it is taken',
      async (request) => {
        const { reads, held, rerender } = await madeOn(request)
        request.make()
        await sent(held)

        rerender(<InterviewPanel changes={1} />)
        await settled()
        expect(reads.count()).toBe(1)

        await accept(held, request.accepted)
        if (request.route === 'remove') {
          // The read that follows a delete is sent after it, so it is current.
          await vi.waitFor(() => {
            expect(reads.count()).toBe(2)
          })
          await act(() => reads.answer(1, interviewWith()))
        }
        await settled()
        expect(reads.count()).toBe(request.route === 'remove' ? 2 : 1)
        request.after()
      },
    )

    it.each(REQUESTS)(
      'reads once after $made fails, when a change came while it was out',
      async (request) => {
        const { reads, held, rerender } = await madeOn(request)
        request.make()
        await sent(held)
        rerender(<InterviewPanel changes={1} />)
        await settled()
        expect(reads.count()).toBe(1)

        await act(() => held.finish(500))

        await vi.waitFor(() => {
          expect(reads.count()).toBe(2)
        })
        await act(() => reads.answer(1, request.before))
        await settled()
        expect(reads.count()).toBe(2)
      },
    )

    it.each(REQUESTS)(
      'reads once after $made is refused, a change while it was out included, and keeps the sentence',
      async (request) => {
        const { reads, held, rerender } = await madeOn(request)
        request.make()
        await sent(held)
        rerender(<InterviewPanel changes={1} />)
        await settled()
        expect(reads.count()).toBe(1)

        await act(() => held.finish(409, { detail: request.refusal }))

        await vi.waitFor(() => {
          expect(reads.count()).toBe(2)
        })
        await act(() => reads.answer(1, request.refused))
        await settled()
        expect(reads.count()).toBe(2)
        expect(alertLine()).toHaveTextContent(request.refusal)
      },
    )

    it('leaves a running turn to its poll, reading nothing more for a change', async () => {
      vi.useFakeTimers()
      const read = heldInterviewReply()
      stubInterviewService({ read: read.reply })
      const { rerender } = render(<InterviewPanel changes={0} />)
      await act(() => vi.advanceTimersByTimeAsync(0))
      await act(() =>
        read.finish(200, interviewWith({ status: 'running', entries: CONVERSATION.slice(0, 3) })),
      )

      rerender(<InterviewPanel changes={1} />)
      await act(() => vi.advanceTimersByTimeAsync(1_999))

      expect(read.count()).toBe(1)
      await act(() => vi.advanceTimersByTimeAsync(1))
      expect(read.count()).toBe(2)
    })
  })

  describe('when the interviewer saves to the profile', () => {
    const SAVED_TITLES = { kind: 'saved', section: 'target_titles' } as const

    it('tells the page when a read holds more saved entries than the one before, not for the first read', async () => {
      vi.useFakeTimers()
      const onSaved = vi.fn()
      const read = heldInterviewReply()
      stubInterviewService({ read: read.reply })
      render(<InterviewPanel onSaved={onSaved} />)
      await act(() => vi.advanceTimersByTimeAsync(0))
      // The first read already holds one saved entry: the profile's own load is current.
      await act(() => read.finish(200, interviewWith({ status: 'running', entries: CONVERSATION.slice(0, 4) })))
      expect(onSaved).not.toHaveBeenCalled()

      await act(() => vi.advanceTimersByTimeAsync(2_000))
      await act(() => read.finish(200, interviewWith({ status: 'running', entries: CONVERSATION.slice(0, 4) })))
      expect(onSaved).not.toHaveBeenCalled()
      await act(() => vi.advanceTimersByTimeAsync(2_000))
      await act(() =>
        read.finish(200, interviewWith({ status: 'running', entries: [...CONVERSATION.slice(0, 4), SAVED_TITLES] })),
      )
      expect(onSaved).toHaveBeenCalledTimes(1)
      await act(() => vi.advanceTimersByTimeAsync(2_000))
      await act(() =>
        read.finish(200, interviewWith({ status: 'waiting', entries: [...CONVERSATION, SAVED_TITLES] })),
      )

      expect(onSaved).toHaveBeenCalledTimes(1)
    })

    it.each(['waiting', 'failed', 'finished'] as const)('tells the page once of a turn it saw end %s', async (status) => {
      vi.useFakeTimers()
      const onTurnEnded = vi.fn()
      const read = heldInterviewReply()
      stubInterviewService({ read: read.reply })
      const { rerender } = render(<InterviewPanel onTurnEnded={onTurnEnded} changes={0} />)
      await act(() => vi.advanceTimersByTimeAsync(0))
      await act(() => read.finish(200, interviewWith({ status: 'running' })))
      await act(() => vi.advanceTimersByTimeAsync(2_000))
      await act(() => read.finish(200, interviewWith({ status: 'running' })))
      expect(onTurnEnded).not.toHaveBeenCalled()

      await act(() => vi.advanceTimersByTimeAsync(2_000))
      await act(() => read.finish(200, interviewWith({ status })))
      expect(onTurnEnded).toHaveBeenCalledTimes(1)
      // A read for another change finds the same turn over.
      rerender(<InterviewPanel onTurnEnded={onTurnEnded} changes={1} />)
      await act(() => vi.advanceTimersByTimeAsync(0))
      await act(() => read.finish(200, interviewWith({ status })))

      expect(read.count()).toBe(4)
      expect(onTurnEnded).toHaveBeenCalledTimes(1)
    })

    it('tells the page of saves made after the conversation was deleted and a new one begun', async () => {
      const onSaved = vi.fn()
      let reads = 0
      stubInterviewService({
        read: () => {
          reads += 1
          return interviewAnswer(
            200,
            reads === 1
              ? interviewWith({ status: 'finished', entries: CONVERSATION.slice(0, 4) })
              : reads === 2
                ? interviewWith()
                : interviewWith({ status: 'waiting', entries: [...CONVERSATION.slice(0, 1), SAVED_TITLES] }),
          )
        },
        remove: () => Promise.resolve(new Response(null, { status: 204 })),
      })
      const user = userEvent.setup()
      const { rerender } = render(<InterviewPanel onSaved={onSaved} changes={0} />)
      await user.click(await screen.findByRole('button', { name: 'Delete the conversation' }))
      await user.click(screen.getByRole('button', { name: 'Delete it' }))
      expect(await screen.findByText(INTRODUCTION)).toBeVisible()

      rerender(<InterviewPanel onSaved={onSaved} changes={1} />)

      expect(await screen.findByText('Saved to your profile: Target titles')).toBeVisible()
      expect(onSaved).toHaveBeenCalledTimes(1)
    })
  })
})
