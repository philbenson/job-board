import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { ListedLead } from '../../api/leads.ts'
import type { ModelProvider } from '../../api/modelProviders.ts'
import type { ResumeOfJob, WrittenResume } from '../../api/tailoredResumes.ts'
import { asksBeforeLeaving } from '../../test/leaving.ts'
import { listedLeadWith } from '../../test/listedLeads.ts'
import { ANTHROPIC, OPENAI } from '../../test/providerAnswers.ts'
import { never, type Reply } from '../../test/requests.ts'
import {
  resumeAnswer,
  resumeOfJobWith,
  stubResumeService,
  writtenResumeWith,
} from '../../test/resumeAnswers.ts'
import { type Stands, thrownAway } from '../../test/writingService.ts'
import { LeadResume } from './LeadResume.tsx'
import { useResumes, useTyping } from './useResumes.ts'

// Clerk replaced by a stand-in that hands out a session token, so no test
// reaches Clerk's servers.
const clerk = vi.hoisted(() => ({
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken: clerk.getToken }),
}))

const HARBOUR = listedLeadWith({ has_resume: true })
const TIDE = listedLeadWith({ posting_id: 8, title: 'Tide Clerk', has_resume: true })
const OF_HARBOUR = 'Harbour Engineer, Ottermere Example, Remote'
const OF_TIDE = 'Tide Clerk, Ottermere Example, Remote'

const LINE = 'Ran a crane scheduler in Go for eight ports, and cut its night alarms by 40%.'
const THEIRS = 'Mara Quill\n\nExperience\nCranes, eight ports.'
const NOT_AS_SHOWN =
  'This resume was changed, written again or thrown away since this page read it, so nothing was saved.'

/** Leads with their resumes, and what a list says in its own lines of those out of sight. */
function List({ leads, provider }: { leads: ListedLead[]; provider: ModelProvider | null }) {
  const resumes = useResumes(leads.map((lead) => lead.posting_id), provider, () => {})
  return (
    <>
      <p aria-label="What the list says">{resumes.said}</p>
      <p aria-label="What the list says went wrong">{resumes.problem}</p>
      <ul>
        {leads.map((lead) => (
          <li key={lead.posting_id} aria-label={lead.title}>
            <LeadResume lead={lead} listed={lead.has_resume} under="h3" resumes={resumes} />
          </li>
        ))}
      </ul>
    </>
  )
}

function mount(leads: ListedLead[] = [HARBOUR], provider: ModelProvider | null = ANTHROPIC) {
  const { rerender } = render(<List leads={leads} provider={provider} />)
  return {
    /** The list read again, with these leads on it. */
    list: (now: ListedLead[]) => {
      rerender(<List leads={now} provider={provider} />)
    },
  }
}

const later = (milliseconds: number) => act(() => vi.advanceTimersByTimeAsync(milliseconds))

const stands = (written: Partial<WrittenResume> = {}, fields: Stands<ResumeOfJob> = {}): Reply =>
  () => resumeAnswer(200, resumeOfJobWith({ resume: writtenResumeWith(written), left: 9, ...fields }))
const none: Reply = () => resumeAnswer(200, resumeOfJobWith())
const taken: Reply = () => resumeAnswer(202, resumeOfJobWith({ running: true, last_asked: 22, left: 9 }))
const lost: Reply = () => resumeAnswer(500, { detail: 'Internal Server Error' })
const refused = (detail: string): Reply => () => resumeAnswer(409, { detail })

const button = (name: string | RegExp) => screen.getByRole('button', { name })
const job = (title = 'Harbour Engineer') => screen.getByRole('listitem', { name: title })
const inJob = (title?: string) => within(job(title))
const statusLine = () => inJob().getAllByRole('status')[0]
const ownHeading = () =>
  screen.getByRole('heading', { name: 'Your resume, tailored for this job' })
const box = (of = OF_HARBOUR) =>
  screen.getByRole('textbox', { name: `The text of the tailored resume for ${of}` })
const noBox = () => {
  expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
}
const type = (text: string) => {
  fireEvent.change(box(), { target: { value: text } })
}

/** Presses a button that has focus, as a person does, and waits for the answer. */
async function press(name: string | RegExp) {
  button(name).focus()
  fireEvent.click(button(name))
  await later(0)
}

const show = (of = OF_HARBOUR) => press(`Show the tailored resume for ${of}`)
const changeText = () => press(/^Change the text/)

describe('a tailored resume, below its lead', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    clerk.getToken.mockResolvedValue('header.payload.signature')
  })

  afterEach(() => {
    cleanup()
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('asks for nothing until it is opened, and says on the button whether there is one', async () => {
    const { asked } = stubResumeService({})
    mount([{ ...HARBOUR, has_resume: false }, TIDE])
    await later(10_000)

    expect(asked).toEqual([])
    expect(button(`Tailor my resume for ${OF_HARBOUR}`)).toHaveTextContent(/^Tailor my resume$/)
    expect(button(`Show the tailored resume for ${OF_TIDE}`)).toHaveTextContent(
      /^Show the tailored resume$/,
    )
  })

  it('says before the first one what it does, what is sent, who pays, and how many are left', async () => {
    stubResumeService({ read: [none], write: [taken] })
    mount([{ ...HARBOUR, has_resume: false }], OPENAI)

    await press(`Tailor my resume for ${OF_HARBOUR}`)

    expect(inJob().getByRole('heading', { level: 4 })).toHaveTextContent(
      'Your resume, tailored for this job',
    )
    expect(job()).toHaveTextContent('It is told to add nothing')
    expect(job()).toHaveTextContent(
      'OpenAI is sent the posting and the text of your resume as you checked it.',
    )
    expect(job()).toHaveTextContent('It runs on your own OpenAI key, which pays for it.')
    expect(job()).toHaveTextContent('10 of 10 tailored resumes left.')

    await press(/^Write it now/)
    expect(statusLine()).toHaveTextContent('Writing your tailored resume…')
  })

  it('shows each line in its order, with the lines of theirs that it came from to open beside it', async () => {
    stubResumeService({ read: [stands()] })
    mount()
    await show()

    expect(job()).toHaveTextContent(/Mara Quill\s+mara@example.com/)
    const parts = inJob().getAllByRole('heading', { level: 5 })
    expect(parts.map((part) => part.textContent)).toEqual(['Experience', 'Employers'])
    const [first] = within(inJob().getByRole('list', { name: 'Experience' })).getAllByRole('listitem')
    expect(first).toHaveTextContent(LINE)
    const source = within(first!).getByText(/Cut its night alarms by 40%\./)
    expect(source).not.toBeVisible()

    fireEvent.click(within(first!).getByText(/^From your resume/))

    expect(source).toBeVisible()
    expect(source).toHaveTextContent(
      /^Ran the crane scheduler in Go for eight ports\.\s+Cut its night alarms by 40%\.$/,
    )
  })

  it('names each source by the line it is of, so that no two under one job are called the same', async () => {
    stubResumeService({ read: [stands()] })
    mount()
    await show()

    const names = inJob().getAllByText(/^From your resume/).map((one) => one.textContent)
    expect(names).toEqual([
      'From your resume, for line 1 under Experience',
      'From your resume, for line 1 under Employers',
    ])
  })

  it('marks a line that is their own words, which has nothing to be held to', async () => {
    stubResumeService({ read: [stands()] })
    mount()
    await show()

    const lines = within(inJob().getByRole('list', { name: 'Experience' })).getAllByRole('listitem')
    expect(lines[1]).toHaveTextContent(/^Kept the timetable of the ferries\. Your own words$/)
    expect(lines[0]).not.toHaveTextContent('Your own words')
    expect(job()).toHaveTextContent('1 line did not pass the check')
  })

  it('asks them to read each line against their own, and says what the check does not catch', async () => {
    stubResumeService({ read: [stands()] })
    mount()
    await show()

    expect(job()).toHaveTextContent('Written by a model from the text of your resume as it was on')
    expect(job()).toHaveTextContent('Read each line against your own before you send it.')
    expect(job()).toHaveTextContent('Look for a degree, a job title or an employer you never had.')
    expect(job()).toHaveTextContent('for a “no” or a “helped” that it leaves out')
    expect(job()).toHaveTextContent(
      'so a line can still say you have a degree you only began, claim more than you did, join two true things into a false one, or leave out something that matters',
    )
  })

  it('shows an address or markup that a posting had the model write as text, never a link', async () => {
    const text = 'See <a href="https://example.com/x">my page</a> https://example.com/y'
    const sections = [{ heading: 'Projects', lines: [{ text, rests_on: [4], own_words: false }] }]
    stubResumeService({ read: [stands({ sections, edited: text, edits: 1 })] })
    mount()
    await show()

    expect(job()).toHaveTextContent(text)
    expect(screen.queryByRole('link')).not.toBeInTheDocument()
  })

  it('has them change the whole text, and shows theirs once it is saved, with what was written still there to open', async () => {
    const { asked, sent } = stubResumeService({
      read: [stands()],
      save: [stands({ edited: THEIRS, edits: 1 })],
    })
    mount()
    await show()

    await changeText()
    expect(box()).toHaveFocus()
    expect(box()).toHaveValue(writtenResumeWith().text)
    expect(job()).toHaveTextContent('Nothing checks what you write here against your resume.')
    expect(inJob().getByText(LINE)).toBeVisible()
    expect(screen.queryByRole('button', { name: /^(Write it|Copy|Throw)/ })).not.toBeInTheDocument()
    type(THEIRS)
    await press(/^Save/)

    expect(asked).toEqual(['GET 7/resume', 'PUT 7/resume/text'])
    expect(sent).toEqual([{ resume: 21, edits: 0, text: THEIRS }])
    noBox()
    expect(statusLine()).toHaveTextContent('Your changes are saved.')
    expect(button(/^Change the text/)).toHaveFocus()
    expect(job()).toHaveTextContent(/This is your own text\..*You began from.*Cranes, eight ports\./)
    expect(job()).not.toHaveTextContent('Written by a model')
    expect(screen.getByText(LINE)).not.toBeVisible()
    fireEvent.click(screen.getByText('What was written, line by line'))
    expect(screen.getByText(LINE)).toBeVisible()
  })

  it('holds what would change the text while another is written', async () => {
    stubResumeService({ read: [stands({ edited: THEIRS, edits: 1 }, { running: true, last_asked: 22 })] })
    mount()
    await show()
    const change = button(/^Change the text/)
    const goBack = button(/^Go back to what was written/)
    expect(change).toHaveAttribute('aria-disabled', 'true')
    expect(goBack).toHaveAttribute('aria-disabled', 'true')

    await changeText()
    await press(/^Go back to what was written/)

    noBox()
    expect(goBack).toBeVisible()
    expect(screen.queryByRole('button', { name: /^Keep it/ })).not.toBeInTheDocument()
  })

  it('holds the box while a save is under way', async () => {
    const { asked } = stubResumeService({ read: [stands()], save: [never] })
    mount()
    await show()
    await changeText()
    type(THEIRS)
    await press(/^Save/)

    expect(statusLine()).toHaveTextContent('Saving…')
    expect(box()).toHaveAttribute('readonly')
    expect(button(/^Stop without saving/)).toHaveAttribute('aria-disabled', 'true')
    await press(/^Stop without saving/)
    expect(button(/^Stop without saving/)).toBeVisible()
    await press(/^Save/)
    expect(asked).toEqual(['GET 7/resume', 'PUT 7/resume/text'])
  })

  it('keeps what they typed when a save is refused, shows what stands, and puts theirs in its place when they save again', async () => {
    const elsewhere = 'Mara Quill\n\nTyped in another tab.'
    const { sent } = stubResumeService({
      read: [stands(), stands({ edited: elsewhere, edits: 1 })],
      save: [refused(NOT_AS_SHOWN), stands({ edited: THEIRS, edits: 2 })],
    })
    mount()
    await show()
    await changeText()
    type(THEIRS)

    await press(/^Save/)

    expect(box()).toHaveValue(THEIRS)
    expect(screen.getAllByRole('alert').map((line) => line.textContent).join('')).toBe(NOT_AS_SHOWN)
    expect(job()).toHaveTextContent('Typed in another tab.')
    expect(job()).toHaveTextContent('Saving puts your text in the place of the one shown above.')
    await press(/^Save/)

    expect(sent).toEqual([
      { resume: 21, edits: 0, text: THEIRS },
      { resume: 21, edits: 1, text: THEIRS },
    ])
    noBox()
    expect(job()).not.toHaveTextContent('Typed in another tab.')
  })

  it('says beside the box which rule a text breaks, and keeps it', async () => {
    const detail = [{ type: 'too_long', loc: ['body', 'text'], msg: 'Must have no more than 15,000 characters' }]
    stubResumeService({ read: [stands()], save: [() => resumeAnswer(422, { detail })] })
    mount()
    await show()
    await changeText()
    type(THEIRS)

    await press(/^Save/)

    const [above, beside] = inJob().getAllByRole('alert')
    expect(above).toBeEmptyDOMElement()
    expect(beside).toHaveTextContent('Must have no more than 15,000 characters.')
    expect(box()).toHaveValue(THEIRS)
    expect(button(/^Save/)).toHaveFocus()
  })

  it('sends no text longer than a resume may be', async () => {
    const { sent } = stubResumeService({ read: [stands()], save: [never] })
    mount()
    await show()
    await changeText()

    type('a'.repeat(15_001))
    expect(job()).toHaveTextContent('15,001 of 15,000 characters')
    await press(/^Save/)
    expect(sent).toEqual([])
  })

  it('takes a save whose answer was lost for made when their text stands, however it was cleaned', async () => {
    stubResumeService({ read: [stands(), stands({ edited: THEIRS, edits: 1 })], save: [lost] })
    mount()
    await show()
    await changeText()
    type(`${THEIRS.replace('\n\n', ' \n\n\t\n\n')}  \n`)

    await press(/^Save/)

    noBox()
    expect(statusLine()).toHaveTextContent('Your changes are saved.')
  })

  it.each([
    ['another text stands', stands({ edited: 'Typed in another tab.', edits: 1 }), 'Could not save that. Try again.'],
    ['nothing changed', stands(), 'Could not save that. Try again.'],
    ['nothing tells', lost, 'Could not tell whether that was saved. Try again: it is safe to press twice.'],
  ])('keeps what they typed when the answer to a save was lost and %s', async (_what, then, says) => {
    stubResumeService({ read: [stands(), then], save: [lost] })
    mount()
    await show()
    await changeText()
    type(THEIRS)

    await press(/^Save/)

    expect(box()).toHaveValue(THEIRS)
    expect(inJob().getAllByRole('alert')[1]).toHaveTextContent(says)
  })

  it('does not take a save for made when only the older text of theirs stands, which it laid out anew', async () => {
    const before = stands({ edited: THEIRS, edits: 1 })
    stubResumeService({ read: [before, before], save: [lost] })
    mount()
    await show()
    await changeText()
    const apart = THEIRS.replace('\nCranes', '\n\nCranes')
    type(apart)

    await press(/^Save/)

    expect(box()).toHaveValue(apart)
    expect(inJob().getAllByRole('alert')[1]).toHaveTextContent('Could not save that. Try again.')
  })

  it.each([
    ['what was written', {}],
    ['their own text', { edited: THEIRS, edits: 1 }],
  ])('closes the box and sends nothing when they save %s as it stands', async (_what, now) => {
    const { asked } = stubResumeService({ read: [stands(now)] })
    mount()
    await show()
    await changeText()
    // The service takes away what stands around a text.
    type(`${box().textContent}\n`)

    await press(/^Save/)

    noBox()
    expect(asked).toEqual(['GET 7/resume'])
    expect(statusLine()).toBeEmptyDOMElement()
    expect(button(/^Change the text/)).toHaveFocus()
    expect(asksBeforeLeaving()).toBe(false)
  })

  it('goes back to what was written when that is the text they save', async () => {
    const { sent } = stubResumeService({
      read: [stands({ edited: THEIRS, edits: 1 })],
      save: [stands({ edits: 2 })],
    })
    mount()
    await show()
    await changeText()
    type(writtenResumeWith().text)

    await press(/^Save/)

    expect(sent).toEqual([{ resume: 21, edits: 1, text: null }])
    noBox()
    expect(statusLine()).toHaveTextContent('What was written is back in its place.')
    expect(asksBeforeLeaving()).toBe(false)
  })

  it('puts a text they left as it was in the place of another that stands by now', async () => {
    const { sent } = stubResumeService({
      read: [stands({ edited: THEIRS, edits: 1 }), stands({ edited: 'Typed in another tab.', edits: 2 })],
      save: [stands({ edited: THEIRS, edits: 3 })],
    })
    mount()
    await show()
    await changeText()
    await press(`Close the tailored resume for ${OF_HARBOUR}`)
    await show()

    await press(/^Save/)

    expect(sent).toEqual([{ resume: 21, edits: 2, text: THEIRS }])
  })

  it('says of a save that ended out of sight only what came of it, and not again why another was not written', async () => {
    let answer: (response: Response) => void = () => {}
    const saving = new Promise<Response>((resolve) => {
      answer = resolve
    })
    stubResumeService({
      read: [stands({}, { failure: 'declined', last_asked: 22 })],
      save: [() => saving],
    })
    mount()
    await show()
    expect(inJob().getByRole('alert')).toHaveTextContent('Your tailored resume was not written.')
    await changeText()
    type(THEIRS)
    await press(/^Save/)
    await press(`Close the tailored resume for ${OF_HARBOUR}`)

    answer(await stands({ edited: THEIRS, edits: 1 }, { failure: 'declined', last_asked: 22 })())
    await later(0)

    expect(screen.getByLabelText('What the list says')).toHaveTextContent(
      `${OF_HARBOUR}: your changes to its tailored resume are saved.`,
    )
    expect(screen.getByLabelText('What the list says went wrong')).toBeEmptyDOMElement()
  })

  it('takes a second save for made when it is refused because the first one was', async () => {
    stubResumeService({
      read: [stands(), lost, stands({ edited: THEIRS, edits: 1 })],
      save: [lost, refused(NOT_AS_SHOWN)],
    })
    mount()
    await show()
    await changeText()
    type(THEIRS)
    await press(/^Save/)

    await press(/^Save/)

    noBox()
    expect(statusLine()).toHaveTextContent('Your changes are saved.')
    expect(inJob().getByRole('alert')).toBeEmptyDOMElement()
  })

  it('does not call a layout saved when what stands, by a save of before, is laid out otherwise', async () => {
    stubResumeService({
      read: [stands(), lost, stands({ edited: THEIRS, edits: 1 })],
      save: [lost, refused(NOT_AS_SHOWN)],
    })
    mount()
    await show()
    await changeText()
    type(THEIRS)
    await press(/^Save/)
    const apart = THEIRS.replace('\nCranes', '\n\nCranes')
    type(apart)

    await press(/^Save/)

    expect(box()).toHaveValue(apart)
    expect(inJob().getAllByRole('alert')[1]).toHaveTextContent(NOT_AS_SHOWN)
  })

  it('sends the text shown when a save before it may have been made, and not once that is known', async () => {
    const { sent } = stubResumeService({
      read: [
        stands({ edited: 'As it was', edits: 1 }),
        lost,
        stands({ edited: THEIRS, edits: 2 }),
      ],
      save: [lost, refused(NOT_AS_SHOWN), stands({ edited: 'As it was', edits: 3 })],
    })
    mount()
    await show()
    await changeText()
    type(THEIRS)
    await press(/^Save/)
    type('As it was')

    await press(/^Save/)

    // Refused, since the first save was made: that one is shown now, and theirs is kept.
    expect(box()).toHaveValue('As it was')
    expect(sent).toHaveLength(2)
    expect(sent[1]).toEqual({ resume: 21, edits: 1, text: 'As it was' })
    await press(/^Save/)
    noBox()
    expect(sent[2]).toEqual({ resume: 21, edits: 2, text: 'As it was' })
    await changeText()
    await press(/^Save/)
    noBox()
    expect(sent).toHaveLength(3)
  })

  it('does not call the text shown saved again when that save never arrived either', async () => {
    const shown = stands({ edited: THEIRS, edits: 1 })
    stubResumeService({ read: [shown, lost, shown], save: [lost, lost] })
    mount()
    await show()
    await changeText()
    type('Another text')
    await press(/^Save/)
    type(THEIRS)

    await press(/^Save/)

    expect(statusLine()).toBeEmptyDOMElement()
    expect(job()).toHaveTextContent('Could not save that. Try again.')
    expect(box()).toHaveValue(THEIRS)
  })

  it('asks before what they typed is lost, and not when they typed nothing', async () => {
    const { asked } = stubResumeService({ read: [stands()] })
    mount()
    await show()
    await changeText()
    await press(/^Stop without saving/)
    noBox()
    expect(button(/^Change the text/)).toHaveFocus()

    await changeText()
    type(THEIRS)
    await press(/^Stop without saving/)
    expect(button(/^Keep it/)).toHaveFocus()
    await press(/^Keep it/)
    expect(box()).toHaveValue(THEIRS)
    expect(box()).toHaveFocus()

    await press(/^Stop without saving/)
    await press(/^Lose what I typed/)
    noBox()
    expect(button(/^Change the text/)).toHaveFocus()
    expect(asked).toEqual(['GET 7/resume'])
    await changeText()
    expect(box()).toHaveValue(writtenResumeWith().text)
  })

  it('asks nothing when they typed nothing and another stands by now', async () => {
    stubResumeService({ read: [stands(), stands({ id: 22, text: 'Written since.' })] })
    mount()
    await show()
    await changeText()
    await press(`Close the tailored resume for ${OF_HARBOUR}`)
    await show()

    await press(/^Stop without saving/)

    noBox()
  })

  it('keeps what they typed while it is closed, and while its lead is off the list', async () => {
    stubResumeService({ read: [stands()] })
    const { list } = mount([HARBOUR, TIDE])
    await show()
    await changeText()
    type(THEIRS)

    await press(`Close the tailored resume for ${OF_HARBOUR}`)
    noBox()
    await show()
    expect(box()).toHaveValue(THEIRS)
    list([TIDE])
    noBox()
    list([HARBOUR])

    expect(box()).toHaveValue(THEIRS)
  })

  it('has the browser ask before the page goes with what they typed, wherever it is held', async () => {
    stubResumeService({
      read: [stands()],
      save: [stands({ edited: THEIRS, edits: 1 })],
    })
    const { list } = mount([HARBOUR, TIDE])
    await show()
    await changeText()
    type(THEIRS)

    expect(asksBeforeLeaving()).toBe(true)
    await press(`Close the tailored resume for ${OF_HARBOUR}`)
    expect(asksBeforeLeaving()).toBe(true)
    list([TIDE])
    expect(asksBeforeLeaving()).toBe(true)
    list([HARBOUR])
    await show()
    await press(/^Save/)
    noBox()
    expect(asksBeforeLeaving()).toBe(false)
  })

  it('has the browser ask nothing while there is nothing to lose', async () => {
    stubResumeService({ read: [stands()] })
    mount()
    await show()
    expect(asksBeforeLeaving()).toBe(false)
    await changeText()
    expect(asksBeforeLeaving()).toBe(false)
    type(THEIRS)
    type(writtenResumeWith().text)
    expect(asksBeforeLeaving()).toBe(false)

    type(THEIRS)
    await press(/^Stop without saving/)
    expect(asksBeforeLeaving()).toBe(true)
    await press(/^Lose what I typed/)
    expect(asksBeforeLeaving()).toBe(false)

    await changeText()
    type(THEIRS)
    cleanup()
    expect(asksBeforeLeaving()).toBe(false)
  })

  it('keeps what they type on in another list while the first one saves', async () => {
    let answer: (response: Response) => void = () => {}
    const saving = new Promise<Response>((resolve) => {
      answer = resolve
    })
    stubResumeService({ read: [stands()], save: [() => saving] })
    function Lists({ applied }: { applied: boolean }) {
      const typing = useTyping()
      const leads = useResumes(applied ? [] : [7], null, () => {}, typing)
      const marked = useResumes(applied ? [7] : [], null, () => {}, typing)
      return (
        <LeadResume
          key={String(applied)}
          lead={HARBOUR}
          listed
          under="h3"
          resumes={applied ? marked : leads}
        />
      )
    }
    const { rerender } = render(<Lists applied={false} />)
    await show()
    await changeText()
    type(THEIRS)
    await press(/^Save/)

    rerender(<Lists applied />)
    await show()
    expect(box()).toHaveValue(THEIRS)
    type(`${THEIRS} And more.`)
    answer(await stands({ edited: THEIRS, edits: 1 })())
    await later(0)

    expect(box()).toHaveValue(`${THEIRS} And more.`)
  })

  it('keeps what they typed for them to copy when the service has no such lead any more', async () => {
    const gone: Reply = () => resumeAnswer(404, { detail: 'no such lead' })
    stubResumeService({ read: [stands(), lost, gone] })
    function Lists({ applied }: { applied: boolean }) {
      const typing = useTyping()
      const leads = useResumes(applied ? [] : [7], null, () => {}, typing)
      const marked = useResumes(applied ? [7] : [], null, () => {}, typing)
      return (
        <LeadResume
          key={String(applied)}
          lead={HARBOUR}
          listed
          under="h3"
          resumes={applied ? marked : leads}
        />
      )
    }
    const { rerender } = render(<Lists applied={false} />)
    await show()
    await changeText()
    type(THEIRS)
    rerender(<Lists applied />)

    await show()
    expect(screen.getByText('Could not load this. Close it and open it again to try.')).toBeVisible()
    noBox()
    await press(/^Close the tailored resume/)
    await show()

    expect(box()).toHaveValue(THEIRS)
    expect(screen.getByText('This job is no longer among those rated for you.')).toBeVisible()
    expect(
      screen.getByText('There is no tailored resume to save this to any more. Copy what you want to keep.'),
    ).toBeVisible()
    expect(button(/^Save/)).toHaveAttribute('aria-disabled', 'true')
    await press(/^Stop without saving/)
    await press(/^Lose what I typed/)
    noBox()
    expect(ownHeading()).toHaveFocus()
  })

  it('holds the box while another is written, which then is not the one they began from', async () => {
    stubResumeService({
      read: [stands(), stands({}, { running: true, last_asked: 22 }), stands({ id: 22 })],
    })
    mount()
    await show()
    await changeText()
    type(THEIRS)
    await press(`Close the tailored resume for ${OF_HARBOUR}`)
    await show()
    expect(box()).toHaveAttribute('readonly')

    await later(3_000)

    expect(box()).not.toHaveAttribute('readonly')
    expect(box()).toHaveValue(THEIRS)
    expect(job()).toHaveTextContent('Saving puts your text in the place of the one shown above.')
  })

  it('says that the one they began from is another by now, when it is read again', async () => {
    const next = writtenResumeWith().sections.slice(0, 1)
    stubResumeService({ read: [stands(), stands({ id: 22, sections: next })] })
    mount()
    await show()
    await changeText()
    type(THEIRS)
    expect(job()).not.toHaveTextContent('Saving puts your text')

    await press(`Close the tailored resume for ${OF_HARBOUR}`)
    await show()

    expect(job()).toHaveTextContent('Saving puts your text in the place of the one shown above.')
  })

  it('keeps what they typed for them to copy when the resume it was for is gone', async () => {
    const { sent } = stubResumeService({ read: [stands(), none], save: [refused(NOT_AS_SHOWN)] })
    mount()
    await show()
    await changeText()
    type(THEIRS)
    await press(/^Save/)

    expect(box()).toHaveValue(THEIRS)
    expect(job()).toHaveTextContent('There is no tailored resume to save this to any more. Copy what you want to keep.')
    expect(button(/^Save/)).toHaveAttribute('aria-disabled', 'true')
    await press(/^Save/)
    expect(sent).toHaveLength(1)
    await press(/^Stop without saving/)
    await press(/^Lose what I typed/)

    expect(ownHeading()).toHaveFocus()
  })

  it('goes back to what was written once they say so again', async () => {
    const { sent } = stubResumeService({
      read: [stands({ edited: THEIRS, edits: 1 })],
      save: [stands({ edits: 2 })],
    })
    mount()
    await show()

    await press(/^Go back to what was written/)
    expect(sent).toEqual([])
    expect(button(/^Keep it/)).toHaveFocus()
    await press(/^Keep it/)
    expect(button(/^Go back to what was written/)).toHaveFocus()
    await press(/^Go back to what was written/)
    await press(/^Go back to it/)

    expect(sent).toEqual([{ resume: 21, edits: 1, text: null }])
    expect(statusLine()).toHaveTextContent('What was written is back in its place.')
    expect(job()).not.toHaveTextContent('Cranes, eight ports.')
    expect(screen.queryByRole('button', { name: /^Go back/ })).not.toBeInTheDocument()
    expect(button(/^Change the text/)).toHaveFocus()
  })

  it('does not ask again, once they went on, what they left unanswered', async () => {
    stubResumeService({ read: [stands({ edited: THEIRS, edits: 1 })] })
    mount()
    await show()
    await press(/^Go back to what was written/)
    await press(`Close the tailored resume for ${OF_HARBOUR}`)
    await show()
    expect(screen.queryByRole('button', { name: /^Keep it/ })).not.toBeInTheDocument()

    await press(/^Throw away/)
    await changeText()
    await press(/^Stop without saving/)

    expect(screen.queryByRole('button', { name: /^Keep it/ })).not.toBeInTheDocument()
    expect(button(/^Change the text/)).toHaveFocus()
  })

  it('says beside the question that it did not go back, and asks again about the one that stands', async () => {
    const { sent } = stubResumeService({
      read: [stands({ edited: THEIRS, edits: 1 })],
      save: [lost],
    })
    mount()
    await show()
    await press(/^Go back to what was written/)

    await press(/^Go back to it/)

    const [above, beside] = inJob().getAllByRole('alert')
    expect(above).toBeEmptyDOMElement()
    expect(beside).toHaveTextContent('Could not save that. Try again.')
    expect(button(/^Go back to it/)).toHaveFocus()
    expect(sent).toHaveLength(1)
  })

  it.each([
    ['another one stands', stands({ id: 22 }), () => button(/^Change the text/)],
    ['none does', none, () => ownHeading()],
  ])('takes the question away with their own text when it is refused as %s, and focus is not lost', async (_what, now, place) => {
    stubResumeService({
      read: [stands({ edited: THEIRS, edits: 1 }), now],
      save: [refused(NOT_AS_SHOWN)],
    })
    mount()
    await show()
    await press(/^Go back to what was written/)

    await press(/^Go back to it/)

    expect(screen.queryByRole('button', { name: /^Go back/ })).not.toBeInTheDocument()
    expect(job()).toHaveTextContent(NOT_AS_SHOWN)
    expect(place()).toHaveFocus()
  })

  it('does not say that it went back when the answer was lost and another one stands', async () => {
    stubResumeService({
      read: [stands({ edited: THEIRS, edits: 1 }), stands({ id: 22 })],
      save: [lost],
    })
    mount()
    await show()
    await press(/^Go back to what was written/)

    await press(/^Go back to it/)

    expect(statusLine()).toBeEmptyDOMElement()
    expect(job()).toHaveTextContent('Could not save that. Try again.')
  })

  it('takes one off the page once it is thrown away, and offers to write the first again', async () => {
    const { asked } = stubResumeService({
      read: [stands({ edited: THEIRS, edits: 3 })],
      remove: [thrownAway],
    })
    mount()
    await show()

    await press(/^Throw away/)
    await press(/^Throw it away/)

    expect(asked).toEqual(['GET 7/resume', 'DELETE 7/resume?resume=21&edits=3'])
    expect(statusLine()).toHaveTextContent('Your tailored resume is thrown away.')
    expect(job()).not.toHaveTextContent('Cranes, eight ports.')
    expect(ownHeading()).toHaveFocus()
  })

  it('asks before another takes the place of what they changed, and names the one they see', async () => {
    const { asked, sent } = stubResumeService({
      read: [stands({ edited: THEIRS, edits: 3 })],
      write: [taken],
    })
    mount()
    await show()

    await press(/^Write it again/)
    expect(asked).toEqual(['GET 7/resume'])
    expect(job()).toHaveTextContent('your own changes go with it')
    expect(button(/^Keep it/)).toHaveFocus()
    await press(/^Keep it/)
    expect(button(/^Write it again/)).toHaveFocus()
    await press(/^Write it again/)
    await press(/^Write it again: /)

    expect(asked).toEqual(['GET 7/resume', 'POST 7/resume'])
    expect(sent).toEqual([{ resume: 21, edits: 3 }])
    expect(button(/^Write it/)).toHaveFocus()
  })

  it.each([
    { edited: THEIRS, says: 'away? Your own changes go with it. Another counts' },
    { edited: null, says: 'away? Another counts' },
  ])('says what throwing one away loses: $says', async ({ edited, says }) => {
    stubResumeService({ read: [stands({ edited })] })
    mount()
    await show()

    await press(/^Throw away/)

    expect(job()).toHaveTextContent(says)
  })

  it('has one that they did not change written again at one press', async () => {
    const { asked } = stubResumeService({ read: [stands()], write: [taken] })
    mount()
    await show()

    await press(/^Write it again/)

    expect(asked).toEqual(['GET 7/resume', 'POST 7/resume'])
  })

  it('copies what stands, theirs once they changed it, and forgets that it did when that is another', async () => {
    const writeText = vi.fn<(text: string) => Promise<void>>().mockResolvedValue()
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    stubResumeService({ read: [stands()], save: [stands({ edited: THEIRS, edits: 1 })] })
    mount()
    await show()
    await press(/^Copy as text/)
    expect(writeText).toHaveBeenLastCalledWith(writtenResumeWith().text)
    expect(screen.getByText('Copied.')).toBeInTheDocument()

    await changeText()
    type(THEIRS)
    await press(/^Save/)
    expect(screen.queryByText('Copied.')).not.toBeInTheDocument()
    await press(/^Copy as text/)

    expect(writeText).toHaveBeenLastCalledWith(THEIRS)
    expect(screen.getByText('Copied.')).toBeInTheDocument()
  })

  it('names the job in each button and box, so that two open at once have none alike', async () => {
    stubResumeService({ read: [stands({ edited: THEIRS, edits: 1 })] })
    mount([HARBOUR, TIDE])
    await show()
    await show(OF_TIDE)
    const names = () =>
      screen
        .getAllByRole('button')
        .map((one) => one.getAttribute('aria-label') ?? one.textContent)
    expect(names()).toHaveLength(12)
    expect(names()).toEqual([...new Set(names())])

    for (const change of screen.getAllByRole('button', { name: /^Change the text/ })) {
      fireEvent.click(change)
    }

    expect(names()).toHaveLength(6)
    expect(names()).toEqual([...new Set(names())])
    expect(box()).not.toBe(box(OF_TIDE))
  })
})
