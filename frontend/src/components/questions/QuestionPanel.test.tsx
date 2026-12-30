import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { useRef, useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Lead } from '../../api/leads.ts'
import type { LastQuestion, QuestionsBody } from '../../api/questions.ts'
import { RELOAD } from '../../api/request.ts'
import { leadWith } from '../../test/markAnswers.ts'
import {
  lastQuestionWith,
  namedLeadWith,
  questionsAnswer,
  questionsWith,
  runningQuestion,
  stubQuestionService,
} from '../../test/questionAnswers.ts'
import { never } from '../../test/requests.ts'
import { failureSentence } from '../wording/interviewFailures.ts'
import { timeText } from '../wording/timeText.ts'
import { QuestionPanel } from './QuestionPanel.tsx'

// Clerk replaced by a stand-in that hands out a session token, so no test
// reaches Clerk's servers.
const clerk = vi.hoisted(() => ({
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken: clerk.getToken }),
}))

// A body that a newer service might send: a last question that this page cannot read.
const newer = () => Promise.resolve(Response.json({ last: 'archived' }))

const NOT_ASKED = 'Could not ask your question. Try again.'
const NOT_KNOWN =
  'Could not tell whether your question was asked. Press Retry to see your last question before you ask it again.'
const LOOK_BELOW =
  'Could not tell whether your question was asked. Your last question is below: look at it before you ask again.'
const SIGN_IN_AGAIN = 'The service did not accept your sign-in. Sign in again.'
const ANSWER = 'The one with the most in common with your profile.'

const JOB = leadWith()
const ANOTHER = leadWith({ posting_id: 8, title: 'Tide Clerk' })

/**
 * The panel as the page holds it: with a job to ask about until it hears to
 * forget it, and a button that sets another.
 */
function Held({ job, onEnded }: { job: Lead | null; onEnded: () => void }) {
  const box = useRef<HTMLTextAreaElement>(null)
  const [about, setAbout] = useState(job)
  return (
    <>
      <button
        type="button"
        onClick={() => {
          setAbout(ANOTHER)
        }}
      >
        Ask about another
      </button>
      <QuestionPanel
        box={box}
        about={about}
        onBack={() => {}}
        onForget={(lead) => {
          setAbout((now) => (now === lead ? null : now))
        }}
        onEnded={onEnded}
      />
    </>
  )
}

/** Puts the panel on the page, and waits for its first read to be answered. */
async function mount(job: Lead | null = null) {
  const onEnded = vi.fn<() => void>()
  render(<Held job={job} onEnded={onEnded} />)
  await later(0)
  return { onEnded }
}

const later = (milliseconds: number) => act(() => vi.advanceTimersByTimeAsync(milliseconds))

const gives = (last: LastQuestion | null, others: Partial<QuestionsBody> = {}) => () =>
  questionsAnswer(200, questionsWith({ last, ...others }))
const taken = (fields: Partial<LastQuestion> = {}) => () =>
  questionsAnswer(202, questionsWith({ last: runningQuestion(fields), left: 19 }))
const lost = () => questionsAnswer(500, { detail: 'Internal Server Error' })

const box = () => screen.getByLabelText('Your question')
const button = (name: string) => screen.getByRole('button', { name })

/** Writes a question and presses Ask, then waits for the reply. */
async function ask(question: string) {
  fireEvent.change(box(), { target: { value: question } })
  button('Ask').focus()
  fireEvent.click(button('Ask'))
  await later(0)
}

describe('the panel to ask about the leads', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    clerk.getToken.mockResolvedValue('header.payload.signature')
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('says what is sent, who pays, that an answer may be wrong and how many questions are left', async () => {
    stubQuestionService({ read: [gives(lastQuestionWith(), { left: 17 })] })
    await mount()

    const said = screen.getByRole('region', { name: 'Ask about your leads' })
    expect(said).toHaveTextContent('It runs on your own key, which pays for it.')
    expect(said).toHaveTextContent(
      'The model’s provider is sent your question and what is read to answer it: your leads and their postings, your profile, and the jobs you marked, with your reasons and updates. Your resume is not sent.',
    )
    expect(said).toHaveTextContent('Each question starts afresh: it is told nothing of the one before.')
    expect(said).toHaveTextContent('A model wrote this answer, and it may be wrong')
    expect(said).toHaveTextContent('17 of 20 questions left.')
  })

  it('asks about the job, says the leads are being read, and then shows the answer', async () => {
    const service = stubQuestionService({
      read: [gives(null), gives(runningQuestion()), gives(lastQuestionWith())],
      ask: [taken({ question: 'What does it pay?', about: namedLeadWith() })],
    })
    const { onEnded } = await mount(JOB)

    await ask('What does it pay?')

    expect(service.asked()).toEqual([{ question: 'What does it pay?', about: 7 }])
    expect(screen.getByRole('status')).toHaveTextContent('Reading your leads…')
    expect(screen.getByRole('region')).toHaveTextContent('About Harbour Engineer at Ottermere Example')
    expect(button('Take this job off')).toBeVisible()
    expect(box()).toHaveValue('What does it pay?')
    expect(box()).toHaveAttribute('readonly')
    expect(button('Ask')).toHaveFocus()

    await later(2_000)
    expect(screen.queryByText(ANSWER)).not.toBeInTheDocument()
    expect(onEnded).not.toHaveBeenCalled()
    await later(2_000)

    expect(screen.getByText(ANSWER)).toBeVisible()
    expect(screen.getByRole('status')).toHaveTextContent('Your question is answered, below.')
    expect(screen.queryByRole('button', { name: 'Take this job off' })).not.toBeInTheDocument()
    expect(box()).toHaveValue('')
    expect(box()).not.toHaveAttribute('readonly')
    expect(button('Ask')).toHaveFocus()
    expect(onEnded).toHaveBeenCalledOnce()
    await later(60_000)
    expect(service.reads()).toHaveLength(3)
  })

  it('makes a link of a lead an answer names, and of nothing else in it', async () => {
    const feed = 'https://jobicy.example.com/jobs/9'
    stubQuestionService({
      read: [
        gives(
          lastQuestionWith({
            answer: [
              { text: 'See https://elsewhere.example.com or ' },
              { lead: namedLeadWith() },
              { text: ', then ' },
              { lead: namedLeadWith({ title: 'Quay Engineer', url: 'javascript:alert(1)' }) },
              { text: ' and ' },
              { lead: namedLeadWith({ title: 'Lock Keeper', url: feed, source: 'jobicy' }) },
            ],
          }),
        ),
      ],
    })
    await mount()

    const links = screen.getAllByRole('link')
    expect(links.map((link) => [link.textContent, link.getAttribute('href')])).toEqual([
      ['Harbour Engineer', 'https://boards.example.com/jobs/7'],
      ['Lock Keeper', feed],
      ['Jobicy', feed],
    ])
    expect(screen.getByRole('region')).toHaveTextContent(
      'See https://elsewhere.example.com or Harbour Engineer at Ottermere Example, then Quay Engineer at Ottermere Example and Lock Keeper at Ottermere Example (From Jobicy)',
    )
  })

  it.each([
    ['timed-out', failureSentence('timed-out', null)],
    [null, failureSentence('unexpected', null)],
  ] as const)('says why a question came to no answer: %s', async (failure, sentence) => {
    stubQuestionService({
      read: [gives(runningQuestion()), gives(lastQuestionWith({ answer: null, failure }))],
    })
    const { onEnded } = await mount()
    expect(screen.getByRole('alert')).toHaveTextContent('')

    await later(2_000)

    expect(screen.getByRole('alert')).toHaveTextContent(sentence)
    expect(screen.getByRole('status')).toHaveTextContent('')
    expect(onEnded).toHaveBeenCalledOnce()
  })

  it('shows no answer to a read that a question has overtaken', async () => {
    let answerFirst: () => void = () => {}
    const slow = () =>
      new Promise<Response>((resolve) => {
        answerFirst = () => {
          void gives(null)().then(resolve)
        }
      })
    stubQuestionService({ read: [slow, never], ask: [taken()] })
    await mount()
    await ask('Which first?')

    answerFirst()
    await later(0)

    expect(screen.getByRole('status')).toHaveTextContent('Reading your leads…')
  })

  it('says why a question was refused, keeps its words and job, and reads the last again', async () => {
    const still = 'Your last question is still being answered; wait for it to finish.'
    const service = stubQuestionService({
      read: [gives(null), gives(runningQuestion()), gives(lastQuestionWith())],
      ask: [() => questionsAnswer(409, { detail: still })],
    })
    await mount(JOB)

    await ask('Which first?')

    expect(screen.getByRole('alert')).toHaveTextContent(still)
    expect(screen.getByRole('status')).toHaveTextContent('Reading your leads…')
    expect(box()).toHaveValue('Which first?')
    expect(button('Take this job off')).toBeVisible()
    expect(service.reads()).toHaveLength(2)
    await later(2_000)
    // The other question's answer takes nothing of this one from the box.
    expect(screen.getByText(ANSWER)).toBeVisible()
    expect(screen.getByRole('alert')).toHaveTextContent(/^$/)
    expect(box()).toHaveValue('Which first?')
    expect(button('Take this job off')).toBeVisible()
  })

  it('keeps the next words when a question of another tab is answered after one of its own was', async () => {
    const own = lastQuestionWith({ question: 'Which first?' })
    const elsewhere = { question: 'Asked elsewhere', asked_at: '2026-12-24T18:00:00Z' }
    stubQuestionService({
      read: [gives(null), gives(own), gives(runningQuestion(elsewhere)), gives(lastQuestionWith(elsewhere))],
      ask: [taken({ question: 'Which first?', asked_at: own.asked_at }), () => questionsAnswer(409, { detail: 'Wait for it' })],
    })
    await mount()
    await ask('Which first?')
    await later(2_000)
    expect(box()).toHaveValue('')

    await ask('And then?')
    await later(2_000)

    expect(screen.getByText(/Asked elsewhere/)).toBeVisible()
    expect(screen.getByRole('status')).toHaveTextContent('Your question is answered, below.')
    expect(box()).toHaveValue('And then?')
  })

  it.each([
    ['cannot be sent', () => Promise.reject(new Error('offline')), NOT_KNOWN],
    ['finds nobody signed in', () => Promise.resolve(null), SIGN_IN_AGAIN],
  ])('keeps Retry, and what it is for, after a question that may have been asked when the next press %s', async (_what, token, said) => {
    const { asked } = stubQuestionService({ read: [gives(null), lost, never], ask: [lost, never] })
    await mount()
    await ask('Which first?')
    expect(screen.getByRole('alert')).toHaveTextContent(NOT_KNOWN)
    clerk.getToken.mockImplementationOnce(token)

    await ask('Which first?')

    expect(asked()).toHaveLength(1)
    expect(screen.getByRole('alert')).toHaveTextContent(said)
    fireEvent.click(button('Retry question'))
    await later(0)
    expect(screen.getByRole('status')).toHaveTextContent('Loading')
  })

  it('leaves the words and the job of a question that failed, ready to be asked again', async () => {
    const failed = lastQuestionWith({ answer: null, failure: 'rate-limited' })
    const service = stubQuestionService({
      read: [gives(null), gives(failed)],
      ask: [taken(), never],
    })
    await mount(JOB)
    await ask('What does it pay?')
    await later(2_000)

    expect(screen.getByRole('alert')).toHaveTextContent(failureSentence('rate-limited', null))
    expect(box()).toHaveValue('What does it pay?')
    expect(button('Take this job off')).toBeVisible()

    fireEvent.click(button('Ask'))
    await later(0)

    expect(service.asked()).toEqual([
      { question: 'What does it pay?', about: 7 },
      { question: 'What does it pay?', about: 7 },
    ])
  })

  it('says nothing of the last failure while the next question is sent', async () => {
    const failed = lastQuestionWith({ answer: null, failure: 'timed-out' })
    stubQuestionService({ read: [gives(failed)], ask: [never] })
    await mount()
    expect(screen.getByRole('alert')).toHaveTextContent(failureSentence('timed-out', null))

    await ask('Which first?')

    expect(screen.getByRole('status')).toHaveTextContent('Sending your question…')
    expect(screen.getByRole('alert')).toHaveTextContent(/^$/)
  })

  it('keeps a job chosen while a question is answered for the next one', async () => {
    stubQuestionService({ read: [gives(null), gives(lastQuestionWith())], ask: [taken()] })
    await mount(JOB)
    await ask('What does it pay?')

    fireEvent.click(button('Ask about another'))
    await later(2_000)

    expect(screen.getByText(ANSWER)).toBeVisible()
    expect(box()).toHaveValue('')
    expect(box()).toHaveAccessibleDescription(/Tide Clerk/)
  })

  const before = lastQuestionWith({ question: 'An earlier one', asked_at: '2026-12-24T14:00:00Z' })

  it.each([
    ['was asked', before, gives(runningQuestion({ question: 'Which first?' })), '', 'Which first?'],
    ['was asked and answered', before, gives(lastQuestionWith({ question: 'Which first?' })), '', ''],
    ['was not asked', before, gives(before), NOT_ASKED, 'Which first?'],
    ['was the first of all, and not asked', undefined, gives(null), NOT_ASKED, 'Which first?'],
    ['cannot be told from an old one in its words', undefined, gives(lastQuestionWith({ question: 'Which first?' })), LOOK_BELOW, 'Which first?'],
    ['cannot be told from another asked elsewhere meanwhile', before, gives(lastQuestionWith({ question: 'Asked in another tab' })), LOOK_BELOW, 'Which first?'],
    ['cannot be told', before, lost, NOT_KNOWN, 'Which first?'],
    ['cannot be told by a page this old', before, newer, RELOAD, 'Which first?'],
  ])('looks up a question whose reply was lost: it %s', async (_what, first, now, said, left) => {
    stubQuestionService({ read: [first === undefined ? lost : gives(first), now], ask: [lost] })
    const { onEnded } = await mount()

    await ask('Which first?')

    expect(screen.getByRole('alert')).toHaveTextContent(said === '' ? /^$/ : said)
    expect(box()).toHaveValue(left)
    const ended = screen.getByRole('status').textContent === 'Your question is answered, below.'
    expect(onEnded).toHaveBeenCalledTimes(ended ? 1 : 0)
    expect(ended).toBe(left === '' && screen.queryByText(ANSWER) !== null)
  })

  it('knows a question whose reply was lost though the service took a space from its end', async () => {
    const kept = lastQuestionWith({ question: 'Which\nfirst?' })
    stubQuestionService({ read: [gives(before), gives(kept)], ask: [lost] })
    await mount()

    await ask(' Which\nfirst? \n')

    expect(screen.getByRole('status')).toHaveTextContent('Your question is answered, below.')
    expect(box()).toHaveValue('')
  })

  it('says to sign in again when a question is refused for the sign-in, keeping it', async () => {
    stubQuestionService({
      read: [gives(before)],
      ask: [() => Promise.resolve(new Response('<html>', { status: 401 }))],
    })
    await mount()

    await ask('Which first?')

    expect(screen.getByRole('alert')).toHaveTextContent(SIGN_IN_AGAIN)
    expect(box()).toHaveValue('Which first?')
  })

  it('says it lost touch while a read fails, and goes on reading', async () => {
    const service = stubQuestionService({
      read: [gives(runningQuestion()), lost, gives(runningQuestion())],
    })
    await mount()

    await later(2_000)
    expect(screen.getByRole('status')).toHaveTextContent('Lost touch with the service; still trying')
    await later(2_000)
    expect(screen.getByRole('status')).toHaveTextContent('Reading your leads…')
    expect(service.reads()).toHaveLength(3)
  })

  it('asks no more for an answer that it is too old to read', async () => {
    const service = stubQuestionService({ read: [gives(runningQuestion()), newer] })
    await mount()

    await later(2_000)
    expect(screen.getByRole('status')).toHaveTextContent(RELOAD)
    await later(60_000)
    expect(service.reads()).toHaveLength(2)
  })

  it('says which job the box is about, and takes it off with focus to the box', async () => {
    const service = stubQuestionService({ read: [gives(null)], ask: [never] })
    await mount(JOB)
    expect(box()).toHaveAccessibleDescription(
      'About Harbour Engineer, Ottermere Example, Remote 0 of 500 characters',
    )

    button('Take this job off').focus()
    fireEvent.click(button('Take this job off'))

    expect(box()).toHaveFocus()
    expect(box()).toHaveAccessibleDescription('0 of 500 characters')
    await ask('Which first?')
    expect(service.asked()).toEqual([{ question: 'Which first?', about: null }])
  })

  it('says from when the next can be asked once none is left, and that it can once that time has come', async () => {
    vi.setSystemTime('2026-12-25T14:59:00Z')
    const next_at = '2026-12-25T15:00:00Z'
    stubQuestionService({ read: [gives(null, { left: 0, next_at })] })
    await mount()

    expect(
      screen.getByText(
        `You have asked 20 questions in the last 24 hours, the most you can. You can ask the next from ${timeText(new Date(next_at))}.`,
      ),
    ).toBeVisible()

    // A page asleep past that time runs no timer, and looks as it comes back.
    vi.setSystemTime('2026-12-25T15:00:00Z')
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'))
    })
    expect(screen.getByText('You can ask the next one now.')).toBeVisible()
  })

  it('sends no more than 500 characters', async () => {
    const service = stubQuestionService({ read: [gives(null)], ask: [never] })
    await mount()

    await ask('x'.repeat(501))
    expect(button('Ask')).toHaveAttribute('aria-disabled', 'true')
    expect(service.asked()).toEqual([])
    await ask('x'.repeat(500))
    expect(service.asked()).toHaveLength(1)
  })

  it('says the last question could not be loaded, and still asks one', async () => {
    stubQuestionService({ read: [lost], ask: [taken()] })
    await mount()
    expect(screen.getByRole('alert')).toHaveTextContent('Could not load your last question.')

    await ask('Which first?')

    expect(screen.getByRole('alert')).toHaveTextContent('')
    expect(screen.getByRole('status')).toHaveTextContent('Reading your leads…')
  })

  it('reads the last question again on Retry, which waits for the one read and then hands focus to the heading', async () => {
    let answer: () => void = () => {}
    const second = new Promise<Response>((resolve) => {
      answer = () => {
        void gives(lastQuestionWith())().then(resolve)
      }
    })
    const service = stubQuestionService({ read: [lost, lost, () => second] })
    await mount()
    expect(screen.getByRole('alert')).toHaveTextContent('Could not load your last question.')
    const retry = button('Retry question')
    retry.focus()
    fireEvent.click(retry)
    await later(0)
    expect(screen.getByRole('alert')).toHaveTextContent('Could not load your last question.')
    expect(retry).toHaveFocus()

    fireEvent.click(retry)
    fireEvent.click(retry)
    await later(0)
    expect(service.reads()).toHaveLength(3)
    expect(retry).toHaveAttribute('aria-disabled', 'true')
    expect(screen.getByRole('status')).toHaveTextContent('Loading your last question…')
    expect(screen.getByRole('alert')).toHaveTextContent(/^$/)
    answer()
    await later(0)

    expect(screen.getByText(ANSWER)).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Retry question' })).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Ask about your leads' })).toHaveFocus()
  })

  it('shows the last question on Retry when it could not tell whether one was asked', async () => {
    stubQuestionService({ read: [gives(before), lost, gives(runningQuestion())], ask: [lost] })
    await mount()
    await ask('Which first?')
    expect(screen.getByRole('alert')).toHaveTextContent(NOT_KNOWN)

    fireEvent.click(button('Retry question'))
    await later(0)

    expect(screen.getByRole('alert')).toHaveTextContent(/^$/)
    expect(screen.getByRole('status')).toHaveTextContent('Reading your leads…')
  })

  it.each([
    ['a question it sent', [gives(null)]],
    ['a read of one being answered', [gives(runningQuestion()), never]],
  ])('gives up %s when it leaves the page, and asks nothing more', async (_what, read) => {
    const service = stubQuestionService({ read, ask: [never] })
    await mount()
    await ask('Which first?')
    await later(2_000)
    const sent = vi.mocked(fetch).mock.calls.at(-1)?.[1]
    expect(sent?.signal?.aborted).toBe(false)
    const reads = service.reads().length

    cleanup()
    await later(60_000)

    expect(sent?.signal?.aborted).toBe(true)
    expect(service.reads()).toHaveLength(reads)
  })
})
