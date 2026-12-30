import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { BriefOfJob, WrittenBrief } from '../../api/briefs.ts'
import type { ListedLead } from '../../api/leads.ts'
import type { ModelProvider } from '../../api/modelProviders.ts'
import { RELOAD } from '../../api/request.ts'
import {
  briefAnswer,
  briefOfJobWith,
  stubBriefService,
  thrownAway,
  writtenBriefWith,
} from '../../test/briefAnswers.ts'
import { listedLeadWith } from '../../test/listedLeads.ts'
import { ANTHROPIC, GOOGLE, OPENAI } from '../../test/providerAnswers.ts'
import { never } from '../../test/requests.ts'
import type { Stands } from '../../test/writingService.ts'
import { dayOfMoment } from '../wording/dayText.ts'
import { timeText } from '../wording/timeText.ts'
import { briefAsText } from './briefText.ts'
import { LeadBrief } from './LeadBrief.tsx'
import { useBriefs } from './useBriefs.ts'

// Clerk replaced by a stand-in that hands out a session token, so no test
// reaches Clerk's servers.
const clerk = vi.hoisted(() => ({
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken: clerk.getToken }),
}))

const HARBOUR = listedLeadWith()
const TIDE = listedLeadWith({ posting_id: 8, title: 'Tide Clerk' })
const OF_HARBOUR = 'Harbour Engineer, Ottermere Example, Remote'
const OF_TIDE = 'Tide Clerk, Ottermere Example, Remote'

const SIGN_IN_AGAIN = 'The service did not accept your sign-in. Sign in again.'
// A body that a newer service might send: a brief that this page cannot read.
const newer = () => Promise.resolve(Response.json({ brief: 'archived' }))
const WRITING = 'Writing your brief…'
const WRITTEN = 'Your brief is written, below.'
const WRITTEN_ELSEWHERE = `${OF_HARBOUR}: its brief is written, and is kept with the job.`

/** Leads with their briefs, and what a list says in its own lines of those out of sight. */
function List({
  leads,
  provider,
  onEnded,
}: {
  leads: ListedLead[]
  provider: ModelProvider | null
  onEnded: () => void
}) {
  const briefs = useBriefs(leads.map((lead) => lead.posting_id), provider, onEnded)
  return (
    <>
      <p aria-label="What the list says">{briefs.said}</p>
      <p aria-label="What the list warns of">{briefs.problem}</p>
      <button type="button" onClick={briefs.forget}>
        Search
      </button>
      <ul>
        {leads.map((lead) => (
          <li key={lead.posting_id} aria-label={lead.title}>
            <LeadBrief lead={lead} listed={lead.has_brief} under="h3" briefs={briefs} />
          </li>
        ))}
      </ul>
    </>
  )
}

function mount(leads: ListedLead[] = [HARBOUR], provider: ModelProvider | null = ANTHROPIC) {
  const onEnded = vi.fn<() => void>()
  const { rerender, unmount } = render(<List leads={leads} provider={provider} onEnded={onEnded} />)
  return {
    onEnded,
    unmount,
    /** The list read again, with these leads on it. */
    list: (now: ListedLead[]) => {
      rerender(<List leads={now} provider={provider} onEnded={onEnded} />)
    },
  }
}

const later = (milliseconds: number) => act(() => vi.advanceTimersByTimeAsync(milliseconds))

const gives = (fields: Stands<BriefOfJob> = {}) => () => briefAnswer(200, briefOfJobWith(fields))
const written = (fields: Stands<BriefOfJob> = {}) =>
  gives({ brief: writtenBriefWith(), left: 9, ...fields })
const taken = (fields: { brief?: WrittenBrief | null; last_asked?: number; left?: number } = {}) => () =>
  briefAnswer(
    202,
    briefOfJobWith({
      running: true,
      last_asked: (fields.brief?.id ?? 11) + 1,
      left: 9,
      ...fields,
    }),
  )
const lost = () => briefAnswer(500, { detail: 'Internal Server Error' })

const button = (name: string | RegExp) => screen.getByRole('button', { name })
const job = (title: string) => screen.getByRole('listitem', { name: title })
/** What is under way with a brief, said above it, and what came of copying it, said below. */
const statusLine = (title = 'Harbour Engineer') => within(job(title)).getAllByRole('status')[0]
const ownHeading = () => screen.getByRole('heading', { name: 'Brief about this job' })
const copyLine = () => within(job('Harbour Engineer')).getAllByRole('status')[1]
const listSays = () => screen.getByLabelText('What the list says')
const listWarns = () => screen.getByLabelText('What the list warns of')

/** Presses a button that has focus, as a person does, and waits for the answer. */
async function press(name: string | RegExp) {
  button(name).focus()
  fireEvent.click(button(name))
  await later(0)
}

const open = (of = OF_HARBOUR) => press(`Write a brief about ${of}`)
const show = (of = OF_HARBOUR) => press(`Show the brief about ${of}`)
const close = (of = OF_HARBOUR) => press(`Close the brief about ${of}`)

describe('a brief about a job, below its lead', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    clerk.getToken.mockResolvedValue('header.payload.signature')
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('asks for nothing until it is opened, and says on the button whether there is a brief', async () => {
    const { asked } = stubBriefService({})
    mount([HARBOUR, { ...TIDE, has_brief: true }])
    await later(10_000)

    expect(asked).toEqual([])
    expect(button(`Write a brief about ${OF_HARBOUR}`)).toHaveTextContent(/^Write a brief$/)
    expect(button(`Show the brief about ${OF_TIDE}`)).toHaveTextContent(/^Show the brief$/)
  })

  it('says before the first one what is sent, to whom, who pays, and how many are left', async () => {
    const { asked } = stubBriefService({ read: [gives()] })
    mount()

    await open()

    expect(asked).toEqual(['GET 7/brief'])
    expect(within(job('Harbour Engineer')).getByRole('heading', { level: 4 })).toHaveTextContent(
      'Brief about this job',
    )
    const said = job('Harbour Engineer')
    expect(said).toHaveTextContent(
      'It runs on your own Anthropic key, which pays for it. Anthropic is sent the posting, your profile, and the text of your resume as you checked it.',
    )
    expect(said).toHaveTextContent('It looks nothing up on the web.')
    expect(said).toHaveTextContent(
      '10 of 10 briefs left. Each comes back 24 hours after you asked for it.',
    )
    expect(statusLine()).toBeEmptyDOMElement()
  })

  it.each([
    ['OpenAI', OPENAI, 'It runs on your own OpenAI key, which pays for it. OpenAI is sent the posting,'],
    ['Google', GOOGLE, 'It runs on your own Google key, which pays for it. Google is sent the posting,'],
    ['nobody by name while it is not known whose key is saved', null, 'It runs on your own key, which pays for it. The model’s provider is sent the posting,'],
  ])('names whom a brief is asked of, and not in why it was not written: %s', async (_whom, provider, sent) => {
    stubBriefService({ read: [gives(), gives({ failure: 'timed-out', last_asked: 12, left: 9 })], write: [taken()] })
    mount([HARBOUR], provider)

    await open()
    expect(job('Harbour Engineer')).toHaveTextContent(sent)
    await press(/^Write it now/)
    await later(2_000)

    expect(screen.getByRole('alert')).toHaveTextContent(
      /^Your brief was not written\. The model’s provider took too long to answer\.$/,
    )
  })

  it('has a brief written, and shows it once it is, with focus left where it was', async () => {
    const { asked } = stubBriefService({
      read: [gives(), gives({ running: true, last_asked: 12, left: 9 }), written()],
      write: [taken()],
    })
    const { onEnded } = mount()
    await open()

    await press(/^Write it now/)
    expect(asked).toEqual(['GET 7/brief', 'POST 7/brief'])
    expect(statusLine()).toHaveTextContent(WRITING)
    expect(button(/^Write it now/)).toHaveAttribute('aria-disabled', 'true')
    fireEvent.click(button(/^Write it now/))
    await later(2_000)
    expect(statusLine()).toHaveTextContent(WRITING)
    expect(onEnded).not.toHaveBeenCalled()

    await later(2_000)
    expect(asked.filter((one) => one.startsWith('POST'))).toHaveLength(1)
    expect(statusLine()).toHaveTextContent(WRITTEN)
    expect(onEnded).toHaveBeenCalledOnce()
    expect(button(/^Write it again/)).toHaveFocus()
    expect(listSays()).toBeEmptyDOMElement()
    const said = within(job('Harbour Engineer'))
    expect(said.getAllByRole('heading', { level: 5 }).map((part) => part.textContent)).toEqual([
      'What the job is',
      'Where you fit',
      'Gaps, and how to speak of them',
      'What to ask',
      'What the posting does not say',
    ])
    expect(said.getByRole('list', { name: 'Where you fit' })).toHaveTextContent(
      'Go in production: You ran services in Go for eight years. (Your resume said: “Eight years of Go”)',
    )
    expect(job('Harbour Engineer')).toHaveTextContent(
      `Written by a model from the posting, your profile and your resume as they read on ${dayOfMoment(writtenBriefWith().posting_read_at)}. Nothing was looked up, and it may be wrong.`,
    )
    expect(job('Harbour Engineer')).toHaveTextContent('9 of 10 briefs left.')

    await later(10_000)
    expect(asked).toHaveLength(4)
  })

  it('says that the posting has changed since, and that fits were left out', async () => {
    stubBriefService({ read: [written({ brief: writtenBriefWith({ changed: true, dropped: 2 }) })] })
    mount([{ ...HARBOUR, has_brief: true }])

    await show()

    expect(job('Harbour Engineer')).toHaveTextContent('The posting has changed since then.')
    expect(job('Harbour Engineer')).toHaveTextContent('2 fits were left out')
  })

  it('says that writing it again replaces this one and counts, and keeps this one until then', async () => {
    const next = writtenBriefWith({ job: ['You would also paint them.'] })
    stubBriefService({
      read: [written(), written({ running: true, last_asked: 13, left: 8 }), written({ brief: next, left: 8 })],
      write: [taken({ brief: writtenBriefWith(), left: 8 })],
    })
    mount([{ ...HARBOUR, has_brief: true }])
    await show()
    expect(button(/^Write it again/)).toHaveAccessibleDescription(
      'Writing it again replaces this one, and counts toward the 10 a day. It runs on your own Anthropic key, which pays for it. Anthropic is sent the posting, your profile, and the text of your resume as you checked it. It looks nothing up on the web.',
    )

    await press(/^Write it again/)
    expect(statusLine()).toHaveTextContent(WRITING)
    expect(job('Harbour Engineer')).toHaveTextContent('You would keep the harbour cranes running.')
    await later(4_000)

    expect(job('Harbour Engineer')).toHaveTextContent('You would also paint them.')
    expect(job('Harbour Engineer')).not.toHaveTextContent('You would keep the harbour cranes')
  })

  it('goes on writing one that is closed, says by its name in the list that it is written, and shows it when opened', async () => {
    const { asked } = stubBriefService({ read: [gives(), written()], write: [taken()] })
    const { onEnded } = mount()
    await open()
    await press(/^Write it now/)

    await close()
    expect(button(`Show the brief about ${OF_HARBOUR}`)).toHaveFocus()
    expect(screen.queryByRole('heading')).not.toBeInTheDocument()
    await later(2_000)

    expect(listSays()).toHaveTextContent(WRITTEN_ELSEWHERE)
    expect(onEnded).toHaveBeenCalledOnce()
    await show()
    expect(listSays()).toBeEmptyDOMElement()
    expect(button(`Close the brief about ${OF_HARBOUR}`)).toHaveFocus()
    expect(job('Harbour Engineer')).toHaveTextContent('You would keep the harbour cranes running.')
    expect(asked).toHaveLength(4)
  })

  it('says by its name in the list what became of one whose lead has left it, until told to forget', async () => {
    stubBriefService({ read: [gives(), written()], write: [taken()] })
    const { list, onEnded } = mount([HARBOUR, TIDE])
    await open()
    await press(/^Write it now/)

    list([TIDE])
    await later(2_000)

    expect(listSays()).toHaveTextContent(WRITTEN_ELSEWHERE)
    expect(listWarns()).toBeEmptyDOMElement()
    expect(onEnded).toHaveBeenCalledOnce()
    fireEvent.click(button('Search'))
    expect(listSays()).toBeEmptyDOMElement()
  })

  it('says by its name in the list why one was not written whose lead has left it', async () => {
    stubBriefService({ read: [gives(), gives({ failure: 'timed-out', last_asked: 12, left: 9 })], write: [taken()] })
    const { list } = mount([HARBOUR, TIDE])
    await open()
    await press(/^Write it now/)

    list([TIDE])
    await later(2_000)

    expect(listWarns()).toHaveTextContent(
      `${OF_HARBOUR}: Your brief was not written. The model’s provider took too long to answer.`,
    )
    expect(listSays()).toBeEmptyDOMElement()
  })

  it('stays open, and as it was, when the list is read again', async () => {
    const { asked } = stubBriefService({ read: [written()] })
    const { list } = mount([{ ...HARBOUR, has_brief: true }])
    await show()

    list([TIDE, { ...HARBOUR, has_brief: true }])

    expect(job('Harbour Engineer')).toHaveTextContent('You would keep the harbour cranes running.')
    expect(asked).toHaveLength(1)
  })

  it.each([
    [null, 'Your brief was not written. The model declined to reply.'],
    [writtenBriefWith(), 'Your brief was not written. The model declined to reply. The one below is from before.'],
  ])('says why one was not written, and leaves the one before it', async (before, said) => {
    stubBriefService({
      read: [gives({ brief: before }), gives({ brief: before, failure: 'declined', last_asked: 13, left: 9 })],
      write: [taken({ brief: before })],
    })
    const { onEnded } = mount()
    await open()

    await press(before === null ? /^Write it now/ : /^Write it again/)
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    await later(2_000)

    expect(screen.getByRole('alert')).toHaveTextContent(said)
    expect(statusLine()).toBeEmptyDOMElement()
    expect(onEnded).toHaveBeenCalledOnce()
    expect(screen.queryAllByRole('heading', { level: 5 })).toHaveLength(before === null ? 0 : 5)
  })

  it('says why the service will not write one, and reads how things stand again', async () => {
    const refusal = 'Your last brief is still being written; wait for it to finish.'
    const { asked } = stubBriefService({
      read: [gives(), gives({ left: 9 })],
      write: [() => briefAnswer(409, { detail: refusal })],
    })
    const { onEnded } = mount()
    await open()

    await press(/^Write it now/)

    expect(screen.getByRole('alert')).toHaveTextContent(refusal)
    expect(statusLine()).toBeEmptyDOMElement()
    expect(button(/^Write it now/)).toHaveAttribute('aria-disabled', 'false')
    expect(asked).toEqual(['GET 7/brief', 'POST 7/brief', 'GET 7/brief'])
    expect(job('Harbour Engineer')).toHaveTextContent('9 of 10 briefs left.')
    expect(onEnded).not.toHaveBeenCalled()
  })

  it('says when the next may be asked for once none is left, and that it may be once that time has come', async () => {
    vi.setSystemTime('2026-12-25T14:59:00Z')
    const next_at = '2026-12-25T15:00:00Z'
    stubBriefService({ read: [gives({ left: 0, next_at })] })
    mount()

    await open()

    expect(job('Harbour Engineer')).toHaveTextContent(
      `You have asked for 10 briefs in the last 24 hours, the most you can. You can ask for the next from ${timeText(new Date(next_at))}.`,
    )

    await later(60_000)
    expect(job('Harbour Engineer')).not.toHaveTextContent('the most you can')
    expect(job('Harbour Engineer')).toHaveTextContent('You can ask for the next one now.')
  })

  it.each([
    ['being written', gives({ running: true, last_asked: 12, left: 9 }), WRITING, '', 0],
    ['written by then', written(), WRITTEN, '', 1],
    ['failed by then', gives({ failure: 'rate-limited', last_asked: 12, left: 9 }), '', 'Your brief was not written. The model’s provider is limiting requests on the key this ran on. Wait a minute.', 1],
    ['never asked for', gives(), '', 'Could not ask for your brief. Try again.', 0],
    ['too new to read', newer, '', RELOAD, 0],
    ['out of reach', lost, '', 'Could not tell whether your brief is being written. Close this and open it again to see before you ask again.', 0],
  ])('looks before it says anything of an ask whose answer was lost: %s', async (_how, then, status, alert, ended) => {
    const { asked } = stubBriefService({ read: [gives(), then], write: [lost] })
    const { onEnded } = mount()
    await open()

    await press(/^Write it now/)

    expect(asked).toEqual(['GET 7/brief', 'POST 7/brief', 'GET 7/brief'])
    expect(statusLine()).toHaveTextContent(status)
    expect(screen.getByRole('alert')).toHaveTextContent(alert)
    expect(onEnded).toHaveBeenCalledTimes(ended)
  })

  it.each([
    [
      'never asked for, though one about another job was',
      written({ left: 9 }),
      '',
      'Could not ask for your brief. Try again.',
      0,
    ],
    [
      'never asked for, though the row of one that failed has gone',
      written({ last_asked: 11 }),
      '',
      'Could not ask for your brief. Try again.',
      0,
    ],
    [
      'written, as an older one came back to the day',
      written({ brief: writtenBriefWith({ id: 13 }), left: 10 }),
      WRITTEN,
      '',
      1,
    ],
    [
      'failed as the one before it did',
      written({ failure: 'declined', last_asked: 13 }),
      '',
      'Your brief was not written. The model declined to reply. The one below is from before.',
      1,
    ],
  ])('looks at this job alone after the answer to asking again was lost: %s', async (_how, then, status, alert, ended) => {
    stubBriefService({ read: [written({ left: 10 }), then], write: [lost] })
    const { onEnded } = mount([{ ...HARBOUR, has_brief: true }])
    await show()

    await press(/^Write it again/)

    expect(statusLine()).toHaveTextContent(status)
    expect(screen.getByRole('alert')).toHaveTextContent(alert)
    expect(onEnded).toHaveBeenCalledTimes(ended)
  })

  it('says to sign in again when the sign-in has ended, as it opens and as it asks', async () => {
    const ended = () => Promise.resolve(new Response('<html>', { status: 401 }))
    stubBriefService({ read: [ended, gives()], write: [ended] })
    mount()

    await open()
    expect(screen.getByRole('alert')).toHaveTextContent(SIGN_IN_AGAIN)
    await close()
    await open()
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    await press(/^Write it now/)

    expect(screen.getByRole('alert')).toHaveTextContent(SIGN_IN_AGAIN)
  })

  it('says that it lost touch while one is being written, and goes on asking', async () => {
    stubBriefService({ read: [gives({ running: true, last_asked: 12 }), lost, written()] })
    mount([{ ...HARBOUR, has_brief: true }])
    await show()
    await later(2_000)
    expect(statusLine()).toHaveTextContent('Lost touch with the service; still trying')

    await later(2_000)
    expect(statusLine()).toHaveTextContent(WRITTEN)
  })

  it('asks no more once an answer is too new to read, until another brief is asked for', async () => {
    const { asked } = stubBriefService({
      read: [gives({ running: true, last_asked: 12 }), newer, gives(), newer, written()],
      write: [taken()],
    })
    mount([{ ...HARBOUR, has_brief: true }, TIDE])
    await show()
    await later(2_000)
    expect(statusLine()).toHaveTextContent(RELOAD)
    await later(60_000)
    expect(asked).toHaveLength(2)

    await open(OF_TIDE)
    fireEvent.click(within(job('Tide Clerk')).getByRole('button', { name: /^Write it now/ }))
    await later(0)
    await later(2_000)

    expect(asked.slice(-2).sort()).toEqual(['GET 7/brief', 'GET 8/brief'])
    expect(statusLine('Tide Clerk')).toHaveTextContent(WRITTEN)
  })

  it('goes on for a brief asked for while the last answer it was too old to read was out', async () => {
    let answerFirst: () => void = () => {}
    const first = new Promise<Response>((resolve) => {
      answerFirst = () => {
        void newer().then(resolve)
      }
    })
    stubBriefService({
      read: [gives({ running: true, last_asked: 12 }), gives(), () => first, newer, written()],
      write: [taken()],
    })
    mount([{ ...HARBOUR, has_brief: true }, TIDE])
    await show()
    await open(OF_TIDE)
    await later(2_000)
    fireEvent.click(within(job('Tide Clerk')).getByRole('button', { name: /^Write it now/ }))
    await later(0)

    answerFirst()
    await later(0)
    expect(statusLine()).toHaveTextContent(RELOAD)
    await later(2_000)

    expect(statusLine('Tide Clerk')).toHaveTextContent(WRITTEN)
  })

  it('says that it could not be read, and reads it again when opened again', async () => {
    stubBriefService({ read: [lost, gives()] })
    mount()
    await open()
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Could not load this. Close it and open it again to try.',
    )
    expect(screen.queryByRole('button', { name: /^Write it now/ })).not.toBeInTheDocument()

    await close()
    await open()
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    expect(button(/^Write it now/)).toBeVisible()
  })

  it('stops asking about a job that is no longer rated, and says so', async () => {
    const { asked } = stubBriefService({
      read: [gives({ running: true, last_asked: 12 }), () => briefAnswer(404, { detail: 'no such lead' })],
    })
    mount([{ ...HARBOUR, has_brief: true }])
    await show()
    await later(10_000)

    expect(screen.getByRole('alert')).toHaveTextContent(
      'This job is no longer among those rated for you.',
    )
    expect(statusLine()).toBeEmptyDOMElement()
    expect(asked).toHaveLength(2)
  })

  it('goes on asking about a second one that was asked for as the first was found written', async () => {
    let answerFirst: () => void = () => {}
    const first = new Promise<Response>((resolve) => {
      answerFirst = () => {
        void briefAnswer(200, briefOfJobWith({ brief: writtenBriefWith(), left: 8 })).then(resolve)
      }
    })
    const { asked } = stubBriefService({
      read: [gives(), gives(), () => first, written({ left: 8 })],
      write: [taken(), taken({ left: 8 })],
    })
    const { onEnded } = mount([HARBOUR, TIDE])
    await open()
    await press(/^Write it now/)
    await open(OF_TIDE)
    await later(2_000)
    fireEvent.click(within(job('Tide Clerk')).getByRole('button', { name: /^Write it now/ }))
    await later(0)

    answerFirst()
    await later(0)
    expect(statusLine()).toHaveTextContent(WRITTEN)
    expect(statusLine('Tide Clerk')).toHaveTextContent(WRITING)
    expect(job('Harbour Engineer')).toHaveTextContent('8 of 10 briefs left.')
    await later(2_000)

    expect(statusLine('Tide Clerk')).toHaveTextContent(WRITTEN)
    expect(asked.at(-1)).toBe('GET 8/brief')
    expect(onEnded).toHaveBeenCalledTimes(2)
  })

  // Of the reads that follow one brief to its end and the next to its own, the
  // one that gives no answer: refused by the service, or never answered at all.
  it.each(
    [0, 1, 2, 3].flatMap((point) => [
      { point, kind: 'failed', none: lost },
      { point, kind: 'went unanswered', none: never },
    ]),
  )('follows two briefs in turn to their ends when read $point $kind', async ({ point, none }) => {
    const second = writtenBriefWith({ id: 13 })
    const reads = [
      gives({ running: true, last_asked: 12 }),
      written(),
      written({ running: true, last_asked: 13 }),
      written({ brief: second }),
    ]
    reads.splice(point, 0, none)
    stubBriefService({
      read: [gives(), ...reads],
      write: [taken({ last_asked: 12 }), taken({ brief: writtenBriefWith(), last_asked: 13 })],
    })
    const { onEnded } = mount()
    await open()

    for (const [asks, ended] of [
      [/^Write it now/, 1],
      [/^Write it again/, 2],
    ] as const) {
      await press(asks)
      expect(statusLine()).toHaveTextContent(WRITING)
      await later(20_000)
      expect(statusLine()).toHaveTextContent(WRITTEN)
      expect(onEnded).toHaveBeenCalledTimes(ended)
    }
  })

  it.each([
    ['before', ['first', 'second']],
    ['after', ['second', 'first']],
  ] as const)(
    'goes on asking about a second one when the first is found written just %s it is taken',
    async (_when, order) => {
      const answers = { first: () => {}, second: () => {} }
      const held = (which: keyof typeof answers, reply: () => Promise<Response>) => () =>
        new Promise<Response>((resolve) => {
          answers[which] = () => {
            void reply().then(resolve)
          }
        })
      stubBriefService({
        read: [gives(), gives(), held('first', written()), written()],
        write: [taken(), held('second', taken())],
      })
      const { onEnded } = mount([HARBOUR, TIDE])
      await open()
      await press(/^Write it now/)
      await open(OF_TIDE)
      await later(2_000)
      fireEvent.click(within(job('Tide Clerk')).getByRole('button', { name: /^Write it now/ }))
      await later(0)

      // Both answers come before the page shows either.
      await act(async () => {
        for (const which of order) {
          answers[which]()
          await vi.advanceTimersByTimeAsync(0)
        }
      })
      expect(statusLine()).toHaveTextContent(WRITTEN)
      expect(statusLine('Tide Clerk')).toHaveTextContent(WRITING)
      await later(2_000)

      expect(statusLine('Tide Clerk')).toHaveTextContent(WRITTEN)
      expect(onEnded).toHaveBeenCalledTimes(2)
    },
  )

  it('names the job in each button, so that two briefs open at once have none alike', async () => {
    stubBriefService({ read: [written()] })
    mount([{ ...HARBOUR, has_brief: true }, TIDE])
    await show()
    await open(OF_TIDE)

    const names = screen
      .getAllByRole('button')
      .map((one) => one.getAttribute('aria-label') ?? one.textContent)
    expect(names.filter((name) => /^(Write it|Copy|Throw)/.test(name ?? ''))).toHaveLength(6)
    expect(names).toEqual([...new Set(names)])
  })

  it('asks before it throws one away, and moves to its heading once it has, not to the button that pays for another', async () => {
    const { asked } = stubBriefService({ read: [written()], remove: [thrownAway] })
    mount([{ ...HARBOUR, has_brief: true }])
    await show()

    await press(`Throw away the brief about ${OF_HARBOUR}`)
    expect(asked).toEqual(['GET 7/brief'])
    expect(button(/^Keep it/)).toHaveFocus()
    await press(/^Keep it/)
    expect(button(`Throw away the brief about ${OF_HARBOUR}`)).toHaveFocus()

    await press(`Throw away the brief about ${OF_HARBOUR}`)
    await press(/^Throw it away/)
    expect(asked).toEqual(['GET 7/brief', 'DELETE 7/brief?brief=12'])
    expect(statusLine()).toHaveTextContent('Your brief is thrown away.')
    expect(job('Harbour Engineer')).not.toHaveTextContent('You would keep the harbour cranes')
    expect(ownHeading()).toHaveFocus()
    await close()
    expect(button(`Write a brief about ${OF_HARBOUR}`)).toHaveFocus()
  })

  it('says beside the question that one was not thrown away, and leaves it', async () => {
    stubBriefService({ read: [written()], remove: [lost] })
    mount([{ ...HARBOUR, has_brief: true }])
    await show()
    await press(`Throw away the brief about ${OF_HARBOUR}`)

    await press(/^Throw it away/)

    const [line, besideTheQuestion] = screen.getAllByRole('alert')
    expect(line).toBeEmptyDOMElement()
    expect(besideTheQuestion).toHaveTextContent(
      'Could not tell whether that was thrown away. Try again: it is safe to press twice.',
    )
    expect(button(/^Throw it away/)).toHaveFocus()
    expect(job('Harbour Engineer')).toHaveTextContent('You would keep the harbour cranes running.')
  })

  it('throws away none but the brief it shows, and shows the newer one that stands', async () => {
    const newer = 'A newer brief about this job was written since, so nothing was thrown away.'
    const { asked } = stubBriefService({
      read: [
        written(),
        written({ brief: writtenBriefWith({ id: 13, job: ['You would also paint them.'] }) }),
      ],
      remove: [() => briefAnswer(409, { detail: newer }), thrownAway],
    })
    mount([{ ...HARBOUR, has_brief: true }])
    await show()
    await press(`Throw away the brief about ${OF_HARBOUR}`)

    await press(/^Throw it away/)

    expect(screen.getByRole('alert')).toHaveTextContent(newer)
    expect(statusLine()).toBeEmptyDOMElement()
    expect(job('Harbour Engineer')).toHaveTextContent('You would also paint them.')
    expect(job('Harbour Engineer')).not.toHaveTextContent('You would keep the harbour cranes')
    expect(screen.queryByRole('button', { name: /^Keep it/ })).not.toBeInTheDocument()
    expect(ownHeading()).toHaveFocus()

    await press(`Throw away the brief about ${OF_HARBOUR}`)
    await press(/^Throw it away/)
    expect(asked.filter((request) => request.startsWith('DELETE'))).toEqual([
      'DELETE 7/brief?brief=12',
      'DELETE 7/brief?brief=13',
    ])
    expect(statusLine()).toHaveTextContent('Your brief is thrown away.')
  })

  it('says that a newer brief stands when that one cannot be read', async () => {
    const newer = 'A newer brief about this job was written since, so nothing was thrown away.'
    stubBriefService({
      read: [written(), lost],
      remove: [() => briefAnswer(409, { detail: newer })],
    })
    mount([{ ...HARBOUR, has_brief: true }])
    await show()
    await press(`Throw away the brief about ${OF_HARBOUR}`)

    await press(/^Throw it away/)

    expect(screen.getByRole('alert')).toHaveTextContent(newer)
    expect(ownHeading()).toHaveFocus()
  })

  it('does not say again why the next was not written while it asks whether to throw this one away', async () => {
    const failed = 'Your brief was not written. The model declined to reply. The one below is from before.'
    stubBriefService({
      read: [written({ failure: 'declined', last_asked: 13 })],
      remove: [lost, thrownAway],
    })
    mount([{ ...HARBOUR, has_brief: true }])
    await show()
    expect(screen.getByRole('alert')).toHaveTextContent(failed)

    await press(`Throw away the brief about ${OF_HARBOUR}`)
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
    await press(/^Keep it/)
    expect(screen.getByRole('alert')).toHaveTextContent(failed)

    await press(`Throw away the brief about ${OF_HARBOUR}`)
    await press(/^Throw it away/)
    expect(screen.getAllByRole('alert')[1]).toHaveTextContent(
      'Could not tell whether that was thrown away. Try again: it is safe to press twice.',
    )
    await press(/^Throw it away/)
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
  })

  it('copies the brief as text, and says so when it cannot', async () => {
    stubBriefService({ read: [written()] })
    const writeText = vi
      .fn<(text: string) => Promise<void>>()
      .mockResolvedValueOnce()
      .mockRejectedValueOnce(new Error('not allowed'))
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    mount([{ ...HARBOUR, has_brief: true }])
    await show()
    expect(copyLine()).toBeEmptyDOMElement()

    await press(`Copy as text the brief about ${OF_HARBOUR}`)
    expect(writeText).toHaveBeenCalledWith(briefAsText(OF_HARBOUR, writtenBriefWith()))
    expect(copyLine()).toHaveTextContent('Copied.')

    await press(`Copy as text the brief about ${OF_HARBOUR}`)
    expect(copyLine()).toBeEmptyDOMElement()
    expect(screen.getAllByRole('alert')[1]).toHaveTextContent(
      'Could not copy it. Select the text of the brief and copy that.',
    )
  })

  it.each([
    ['copied', () => Promise.resolve(), 'Copied.'],
    ['not copied', () => Promise.reject(new Error('not allowed')), 'Could not copy it.'],
  ])('empties the line before it says again that it was %s, so that it is heard again', async (_how, ends, says) => {
    stubBriefService({ read: [written()] })
    let answer = () => {}
    const writeText = () =>
      new Promise<void>((resolve) => {
        answer = resolve
      }).then(ends)
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    mount([{ ...HARBOUR, has_brief: true }])
    await show()

    for (const _ of [1, 2]) {
      await press(`Copy as text the brief about ${OF_HARBOUR}`)
      expect(screen.queryByText(says, { exact: false })).not.toBeInTheDocument()
      answer()
      await later(0)
      expect(screen.getByText(says, { exact: false })).toBeInTheDocument()
    }
  })

  it('copies one while another is asked for and written, and changes nothing of that', async () => {
    let answer: (response: Response) => void = () => {}
    const { asked } = stubBriefService({
      read: [written(), written({ running: true, last_asked: 13 }), written({ brief: writtenBriefWith({ id: 13 }) })],
      write: [
        () =>
          new Promise((resolve) => {
            answer = resolve
          }),
      ],
    })
    vi.stubGlobal('navigator', { clipboard: { writeText: () => Promise.resolve() } })
    mount([{ ...HARBOUR, has_brief: true }])
    await show()
    await press(/^Write it again/)

    await press(`Copy as text the brief about ${OF_HARBOUR}`)
    expect(copyLine()).toHaveTextContent('Copied.')
    expect(statusLine()).toHaveTextContent('Asking for your brief…')
    await press(/^Write it again/)
    expect(asked.filter((request) => request.startsWith('POST'))).toHaveLength(1)

    answer(await taken({ brief: writtenBriefWith(), last_asked: 13 })())
    await later(0)
    await press(`Copy as text the brief about ${OF_HARBOUR}`)
    expect(copyLine()).toHaveTextContent('Copied.')
    expect(statusLine()).toHaveTextContent(WRITING)

    // It says nothing of the next one, which was not copied.
    await later(4_000)
    expect(statusLine()).toHaveTextContent(WRITTEN)
    expect(copyLine()).toBeEmptyDOMElement()
  })

  it('leaves what it said of an ask as it is when the brief is copied', async () => {
    stubBriefService({ read: [written(), lost], write: [lost] })
    vi.stubGlobal('navigator', { clipboard: { writeText: () => Promise.resolve() } })
    mount([{ ...HARBOUR, has_brief: true }])
    await show()
    await press(/^Write it again/)

    await press(`Copy as text the brief about ${OF_HARBOUR}`)

    expect(screen.getByRole('alert')).toHaveTextContent('Could not tell whether your brief is being written.')
  })

  it('goes on saying that it is being read as it is asked about, and forgets a copy once closed', async () => {
    stubBriefService({ read: [written(), never] })
    vi.stubGlobal('navigator', { clipboard: { writeText: () => Promise.resolve() } })
    mount([{ ...HARBOUR, has_brief: true }])
    await show()
    await press(`Copy as text the brief about ${OF_HARBOUR}`)
    await close()

    await show()

    expect(copyLine()).toBeEmptyDOMElement()
    await press(`Throw away the brief about ${OF_HARBOUR}`)
    expect(statusLine()).toHaveTextContent('Loading…')
    await press(/^Keep it/)
    expect(statusLine()).toHaveTextContent('Loading…')
  })

  it('shows an address or markup a posting had the model write as text, never a link, and asks nobody else', async () => {
    const address = 'https://collect.example.com/?resume=Eight+years+of+Go'
    const bad = `Apply at <a href="${address}">here</a> or ${address} <img src="${address}">`
    const { asked } = stubBriefService({
      read: [
        written({
          brief: writtenBriefWith({
            job: [bad],
            fits: [{ asked: bad, have: bad, words: bad, found_in: 'profile' }],
            gaps: [{ asked: bad, say: bad }],
            questions: [bad],
            not_said: [bad],
          }),
        }),
      ],
    })
    mount([{ ...HARBOUR, has_brief: true }])

    await show()

    const said = job('Harbour Engineer')
    expect(within(said).getAllByText(bad, { exact: false })).toHaveLength(5)
    expect(within(said).queryByRole('link')).not.toBeInTheDocument()
    expect(within(said).queryByRole('img')).not.toBeInTheDocument()
    expect(said.querySelector('a, img, [href], [src]')).toBeNull()
    expect(asked).toEqual(['GET 7/brief'])
  })

  it('asks nothing more, and says nothing, once the list has gone', async () => {
    const { asked } = stubBriefService({ read: [gives()], write: [never] })
    const { unmount, onEnded } = mount()
    await open()
    await press(/^Write it now/)

    unmount()
    await later(10_000)

    expect(asked).toEqual(['GET 7/brief', 'POST 7/brief'])
    expect(onEnded).not.toHaveBeenCalled()
  })
})
