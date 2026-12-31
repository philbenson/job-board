import { fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { Update } from '../../api/applicationUpdates.ts'
import type { Mark } from '../../api/marks.ts'
import { leadWith, markWith, TOO_MANY, updateWith } from '../../test/markAnswers.ts'
import { comeBack, marksService, settle } from '../../test/marksService.ts'
import { dayText } from '../wording/dayText.ts'
import { MarksPanel } from './MarksPanel.tsx'

vi.mock('@clerk/react', () => {
  const getToken = () => Promise.resolve('header.payload.signature')
  return { useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken }) }
})

const HEARD: Update = updateWith({ id: 1, happened_on: '2026-12-02', stage: 'heard-back' })
const SCREEN: Update = updateWith({
  id: 2,
  happened_on: '2026-12-09',
  stage: 'recruiter-screen',
  note: 'Asked about <b>pay</b>.',
})
const JOB = 'Job 1, Ottermere Example, Remote'

function job(posting_id: number, updates: Update[] = []): Mark {
  return markWith({ updates, lead: leadWith({ posting_id, title: `Job ${posting_id}` }) })
}

const user = userEvent.setup({ advanceTimers: vi.advanceTimersByTime })

/** The panel over `marks`, with the updates on the first of them opened. */
async function open(marks: Mark[]) {
  const api = marksService(marks)
  render(
    <>
      <MarksPanel kind="applied" />
      <input aria-label="elsewhere" />
    </>,
  )
  await screen.findByText(/^Showing/)
  const summary = screen.getAllByText(/^(No|\d+) updates?/)[0]
  if (summary === undefined) {
    throw new Error('no updates on the page')
  }
  await user.click(summary)
  return { ...api, summary }
}

function first(): HTMLElement {
  const item = screen.getByRole('heading', { level: 3, name: 'Job 1' }).closest('li')
  if (item === null) {
    throw new Error('no such job on the page')
  }
  return item
}

/** What the first job's updates say, in the order they are shown. */
function said(): (string | null)[] {
  const list = within(first()).queryByRole('list', { name: `Updates on ${JOB}` })
  return list === null
    ? []
    : within(list)
        .getAllByRole('listitem')
        .map((item) => item.querySelector('p')?.textContent ?? null)
}

function button(name: string): HTMLElement {
  return within(first()).getByRole('button', { name })
}

function form(name = `Add an update on ${JOB}`) {
  return within(within(first()).getByRole('form', { name }))
}

async function fill(stage: string, day?: string, note?: string, at = form()) {
  await user.selectOptions(at.getByLabelText('Stage'), stage)
  if (day !== undefined) {
    fireEvent.change(at.getByLabelText('Day'), { target: { value: day } })
  }
  if (note !== undefined) {
    await user.clear(at.getByLabelText('Note (optional)'))
    await user.type(at.getByLabelText('Note (optional)'), note)
  }
}

const NOT_KNOWN =
  'Could not tell whether that was saved. Look at the updates before adding it again.'
const SIGN_IN_AGAIN = 'The service did not accept your sign-in. Sign in again.'
const ADD = `Add an update on ${JOB}`
const SCREEN_NAME = `Recruiter screen on ${dayText('2026-12-09')} for ${JOB}`
const HEARD_NAME = `Heard back on ${dayText('2026-12-02')} for ${JOB}`

beforeEach(() => {
  // Half past nine in the evening in New York, where it is the 19th, and the
  // 20th in London.
  vi.stubEnv('TZ', 'America/New_York')
  vi.useFakeTimers({ now: new Date('2026-12-20T02:30:00Z'), shouldAdvanceTime: true })
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllEnvs()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe("a job's updates", () => {
  it('are counted, listed the latest first, and the latest stage is among the facts', async () => {
    const { summary } = await open([job(1, [SCREEN, HEARD])])

    expect(summary.closest('summary')).toHaveTextContent(`2 updates on ${JOB}`)
    expect(first()).toHaveTextContent('· Recruiter screen on Dec 9, 2026')
    expect(said()).toEqual(['Recruiter screen on Dec 9, 2026', 'Heard back on Dec 2, 2026'])
    expect(within(first()).getByText('Asked about <b>pay</b>.')).toBeVisible()
  })

  it('are said to be none when there are none, and one when there is one', async () => {
    const { summary } = await open([job(1), job(2, [HEARD])])

    expect(summary.closest('summary')).toHaveTextContent(`No updates yet: add one on ${JOB}`)
    expect(screen.getByText(/^1 update(?!s)/)).toBeInTheDocument()
    expect(first()).toHaveTextContent(/Marked [^·]*No updates yet: add one/)
  })

  it('are not asked for on a job passed on', async () => {
    marksService([markWith({ kind: 'passed', lead: leadWith({ title: 'Job 1' }) })])
    render(<MarksPanel kind="passed" />)
    await screen.findByText('Showing 1 of 1.')

    expect(first()).not.toHaveTextContent(/update/)
    expect(within(first()).queryByRole('form')).not.toBeInTheDocument()
  })
})

describe('adding an update', () => {
  it("starts from the person's own today with no stage, and puts it in its place", async () => {
    const api = await open([job(1, [SCREEN, HEARD])])
    expect(form().getByLabelText('Day')).toHaveValue('2026-12-19')
    expect(form().getByLabelText('Day')).toHaveAttribute('max', '2026-12-19')
    expect(form().getByLabelText('Stage')).toHaveDisplayValue('Choose one')

    await fill('Interview', '2026-12-04', ' With two engineers. ')
    await user.click(button(ADD))
    await settle()

    expect(api.asked).toEqual(['GET ?kind=applied&offset=0', 'POST /1/updates'])
    expect(api.sent).toEqual([
      { happened_on: '2026-12-04', stage: 'interview', note: 'With two engineers.' },
    ])
    expect(said()).toEqual([
      'Recruiter screen on Dec 9, 2026',
      'Interview on Dec 4, 2026',
      'Heard back on Dec 2, 2026',
    ])
    expect(api.summary).toHaveTextContent('3 updates')
    expect(screen.getByRole('status')).toHaveTextContent(/^Saved$/)
    // Ready for the next, with focus where it was.
    expect(form().getByLabelText('Day')).toHaveValue('2026-12-19')
    expect(form().getByLabelText('Stage')).toHaveDisplayValue('Choose one')
    expect(form().getByLabelText('Note (optional)')).toHaveValue('')
    expect(button(ADD)).toHaveFocus()
  })

  it('sends today as it is shown, and no note when none is written', async () => {
    const api = await open([job(1)])

    await fill('Offer')
    await user.click(button(ADD))
    await settle()

    expect(api.sent).toEqual([{ happened_on: '2026-12-19', stage: 'offer', note: null }])
    expect(first()).toHaveTextContent('· Offer on Dec 19, 2026')
  })

  it.each([
    ['', 'Offer', 'Choose the day it happened.', 'Day'],
    // Today in London already, but not where the person is.
    ['2026-12-20', 'Offer', 'That day is after today. Choose today or a day before it.', 'Day'],
    // A year typed with a digit too many, which a comparison of letters puts first.
    ['12026-01-01', 'Offer', 'That day is after today. Choose today or a day before it.', 'Day'],
    ['2026-12-18', 'Choose one', 'Choose a stage.', 'Stage'],
  ])('is refused on the page with the day "%s" and the stage "%s"', async (day, stage, sentence, field) => {
    const api = await open([job(1)])

    await fill(stage, day, 'Kept')
    await user.click(button(ADD))

    expect(form().getByRole('alert')).toHaveTextContent(sentence)
    expect(form().getByLabelText(field)).toHaveFocus()
    expect(form().getByLabelText('Note (optional)')).toHaveValue('Kept')
    expect(api.sent).toEqual([])
  })

  it('moves on to the new day at midnight while nothing is filled in', async () => {
    const api = await open([job(1)])

    vi.setSystemTime(new Date('2026-12-20T05:30:00Z'))
    await fill('Offer')

    expect(form().getByLabelText('Day')).toHaveValue('2026-12-20')
    await user.click(button(ADD))
    await settle()
    expect(api.sent).toEqual([{ happened_on: '2026-12-20', stage: 'offer', note: null }])
  })

  it.each([
    ['a stage', () => user.selectOptions(form().getByLabelText('Stage'), 'Offer')],
    ['a letter of the note', () => user.type(form().getByLabelText('Note (optional)'), 'T')],
  ])('keeps the day it showed past midnight once it has %s', async (_name, change) => {
    const api = await open([job(1)])
    await change()

    vi.setSystemTime(new Date('2026-12-20T05:30:00Z'))
    await fill('Offer', undefined, 'The day before')

    expect(form().getByLabelText('Day')).toHaveValue('2026-12-19')
    await user.click(button(ADD))
    await settle()
    expect(api.sent).toEqual([
      { happened_on: '2026-12-19', stage: 'offer', note: 'The day before' },
    ])
  })

  it('takes no more of a note than the service keeps', async () => {
    await open([job(1)])

    expect(form().getByLabelText('Note (optional)')).toHaveAttribute('maxlength', '500')
  })

  it.each([
    ['a refusal', 409, TOO_MANY, TOO_MANY],
    ['a failure', 500, 'down', NOT_KNOWN],
    ['a sign-in that has ended', 401, 'Not authenticated', SIGN_IN_AGAIN],
  ])('keeps what was typed through %s, and says why beside it', async (_name, status, detail, sentence) => {
    const api = await open([job(1, [HEARD])])
    await fill('Interview', '2026-12-04', 'Two engineers')
    api.refuse(status, { detail })

    await user.click(button(ADD))
    await settle()

    expect(form().getByRole('alert')).toHaveTextContent(sentence)
    expect(form().getByLabelText('Day')).toHaveValue('2026-12-04')
    expect(form().getByLabelText('Stage')).toHaveDisplayValue('Interview')
    expect(form().getByLabelText('Note (optional)')).toHaveValue('Two engineers')
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
    expect(button(ADD)).toHaveFocus()

    await user.click(button(ADD))
    await settle()
    expect(form().queryByRole('alert')).not.toBeInTheDocument()
    expect(said()).toHaveLength(2)
  })

  it('shows the update that was saved although its answer was lost, before any second press', async () => {
    const api = await open([job(1, [HEARD])])
    await fill('Interview', '2026-12-04', 'Two engineers')
    api.lose()

    await user.click(button(ADD))
    await settle()

    expect(form().getByRole('alert')).toHaveTextContent(NOT_KNOWN)
    expect(said()).toEqual(['Interview on Dec 4, 2026', 'Heard back on Dec 2, 2026'])
    expect(api.summary).toHaveTextContent('2 updates')
    expect(form().getByLabelText('Note (optional)')).toHaveValue('Two engineers')
    expect(form().getByLabelText('Stage')).toHaveDisplayValue('Interview')
    expect(button(ADD)).toHaveFocus()
    expect(api.asked.slice(1)).toEqual(['POST /1/updates', 'GET ?kind=applied&offset=0'])
  })

  it('holds every button while it runs, and sends one change at a time', async () => {
    const api = await open([job(1, [HEARD])])
    await fill('Interview', undefined, 'Two engineers')
    const go = api.hold()

    await user.click(button(ADD))
    expect(screen.getByRole('status')).toHaveTextContent('Saving…')
    for (const name of [ADD, `Correct ${HEARD_NAME}`, `Remove ${HEARD_NAME}`, `Undo the mark on ${JOB}`]) {
      expect(button(name)).toHaveAttribute('aria-disabled', 'true')
      await user.click(button(name))
    }
    await user.type(form().getByLabelText('Note (optional)'), ' more')
    expect(form().getByLabelText('Note (optional)')).toHaveValue('Two engineers')
    go()
    await settle()

    expect(api.asked.slice(1)).toEqual(['POST /1/updates'])
    expect(said()).toHaveLength(2)
    expect(button(ADD)).toHaveAttribute('aria-disabled', 'false')
  })

  it('is not undone by a list asked for before it', async () => {
    const api = await open([job(1)])
    const go = api.hold()
    comeBack()
    await settle()

    await fill('Offer')
    await user.click(button(ADD))
    await settle()
    expect(said()).toEqual(['Offer on Dec 19, 2026'])
    go()
    await settle()

    expect(said()).toEqual(['Offer on Dec 19, 2026'])
    expect(api.asked.slice(1)).toEqual([
      'GET ?kind=applied&offset=0',
      'POST /1/updates',
      'GET ?kind=applied&offset=0',
    ])
  })
})

describe('correcting an update', () => {
  it('turns it into a form filled in, and shows what was saved in its new place', async () => {
    const api = await open([job(1, [SCREEN, HEARD])])

    await user.click(button(`Correct ${SCREEN_NAME}`))
    const correcting = form(`Correct ${SCREEN_NAME}`)
    expect(correcting.getByLabelText('Day')).toHaveFocus()
    expect(correcting.getByLabelText('Day')).toHaveValue('2026-12-09')
    expect(correcting.getByLabelText('Stage')).toHaveDisplayValue('Recruiter screen')
    expect(correcting.getByLabelText('Note (optional)')).toHaveValue('Asked about <b>pay</b>.')

    await fill('Final round', '2026-12-01', undefined, correcting)
    await user.click(button(`Save ${SCREEN_NAME}`))
    await settle()

    expect(api.asked[1]).toBe('PUT /1/updates/2')
    expect(api.sent).toEqual([
      { happened_on: '2026-12-01', stage: 'final-round', note: 'Asked about <b>pay</b>.' },
    ])
    expect(said()).toEqual(['Heard back on Dec 2, 2026', 'Final round on Dec 1, 2026'])
    expect(button(`Correct Final round on Dec 1, 2026 for ${JOB}`)).toHaveFocus()
  })

  it('does not save while the Enter that opened the form is still held down', async () => {
    const api = await open([job(1, [HEARD])])
    button(`Correct ${HEARD_NAME}`).focus()

    await user.keyboard('{Enter>6/}')
    await settle()

    expect(form(`Correct ${HEARD_NAME}`).getByLabelText('Day')).toHaveFocus()
    expect(api.sent).toEqual([])
  })

  it('keeps a day saved where it was already the day after, and takes no other day to come', async () => {
    const api = await open([job(1, [updateWith({ ...HEARD, happened_on: '2026-12-20' })])])
    const name = `Heard back on Dec 20, 2026 for ${JOB}`
    await user.click(button(`Correct ${name}`))
    const correcting = form(`Correct ${name}`)
    expect(correcting.getByLabelText('Day')).toHaveAttribute('max', '2026-12-20')

    await fill('Heard back', '2026-12-21', 'By phone', correcting)
    await user.click(button(`Save ${name}`))
    expect(correcting.getByRole('alert')).toHaveTextContent('That day is after today.')
    expect(api.sent).toEqual([])

    await fill('Heard back', '2026-12-20', undefined, correcting)
    await user.click(button(`Save ${name}`))
    await settle()
    expect(api.sent).toEqual([{ happened_on: '2026-12-20', stage: 'heard-back', note: 'By phone' }])
  })

  it('leaves it as it was on Cancel, with focus back on Correct', async () => {
    const api = await open([job(1, [HEARD])])
    await user.click(button(`Correct ${HEARD_NAME}`))
    await fill('Offer', undefined, undefined, form(`Correct ${HEARD_NAME}`))

    await user.click(button(`Cancel correcting ${HEARD_NAME}`))

    expect(said()).toEqual(['Heard back on Dec 2, 2026'])
    expect(button(`Correct ${HEARD_NAME}`)).toHaveFocus()
    expect(api.sent).toEqual([])
  })

  it('says when it was removed elsewhere, and keeps what was typed', async () => {
    const api = await open([job(1, [HEARD])])
    await user.click(button(`Correct ${HEARD_NAME}`))
    const correcting = form(`Correct ${HEARD_NAME}`)
    await fill('Offer', undefined, 'By Friday', correcting)
    api.refuse(404, { detail: 'no such update' })

    await user.click(button(`Save ${HEARD_NAME}`))
    await settle()

    expect(correcting.getByRole('alert')).toHaveTextContent(
      'This update is no longer there. It was removed somewhere else.',
    )
    expect(correcting.getByLabelText('Note (optional)')).toHaveValue('By Friday')
  })

  it('shows what was saved although its answer was lost, and keeps the form open', async () => {
    const api = await open([job(1, [HEARD])])
    await user.click(button(`Correct ${HEARD_NAME}`))
    await fill('Offer', undefined, undefined, form(`Correct ${HEARD_NAME}`))
    api.lose()

    await user.click(button(`Save ${HEARD_NAME}`))
    await settle()

    expect(first()).toHaveTextContent('· Offer on Dec 2, 2026')
    const correcting = form(`Correct Offer on Dec 2, 2026 for ${JOB}`)
    expect(correcting.getAllByRole('alert').map((alert) => alert.textContent)).toEqual([
      'Could not tell whether that was saved. Try again: it is safe to press twice.',
    ])
  })

  it('says when it was changed elsewhere since it was opened, and saves over that all the same', async () => {
    const api = await open([job(1, [SCREEN, HEARD])])
    await user.click(button(`Correct ${HEARD_NAME}`))
    await fill('Interview', undefined, 'Mine', form(`Correct ${HEARD_NAME}`))
    expect(within(first()).queryByRole('alert')).not.toBeInTheDocument()
    api.update(1, [SCREEN, { ...HEARD, stage: 'offer', note: 'Theirs' }])
    comeBack()
    await settle()

    const name = `Offer on Dec 2, 2026 for ${JOB}`
    expect(form(`Correct ${name}`).getByRole('alert')).toHaveTextContent(
      'This update was changed somewhere else. Saving replaces it.',
    )
    expect(form(`Correct ${name}`).getByLabelText('Note (optional)')).toHaveValue('Mine')

    await user.click(button(`Save ${name}`))
    await settle()
    expect(api.sent).toEqual([{ happened_on: '2026-12-02', stage: 'interview', note: 'Mine' }])
    expect(said()).toEqual(['Recruiter screen on Dec 9, 2026', 'Interview on Dec 2, 2026'])
    expect(within(first()).queryByRole('alert')).not.toBeInTheDocument()
  })

  it.each<[string, Partial<Update>]>([
    ['day', { happened_on: '2026-12-03' }],
    ['stage', { stage: 'offer' }],
    ['note', { note: 'Theirs' }],
  ])('says so when only the %s was changed elsewhere', async (_name, theirs) => {
    const api = await open([job(1, [HEARD])])
    await user.click(button(`Correct ${HEARD_NAME}`))
    api.update(1, [{ ...HEARD, ...theirs }])
    comeBack()
    await settle()

    expect(within(first()).getByRole('alert')).toHaveTextContent(/changed somewhere else/)
  })

  it('stays open with what was typed when the update is removed elsewhere, until Cancel', async () => {
    const api = await open([job(1, [SCREEN, HEARD])])
    await user.click(button(`Correct ${SCREEN_NAME}`))
    await fill('Offer', undefined, 'By Friday', form(`Correct ${SCREEN_NAME}`))
    api.update(1, [HEARD])
    comeBack()
    await settle()

    expect(api.summary).toHaveTextContent('1 update')
    const correcting = form(`Correct ${SCREEN_NAME}`)
    expect(correcting.getByRole('alert')).toHaveTextContent(
      'This update was removed somewhere else, so it can no longer be saved.',
    )
    expect(correcting.getByLabelText('Note (optional)')).toHaveValue('By Friday')
    expect(correcting.getByLabelText('Note (optional)')).toHaveFocus()

    await user.click(button(`Cancel correcting ${SCREEN_NAME}`))
    expect(said()).toEqual(['Heard back on Dec 2, 2026'])
    expect(button(`Correct ${HEARD_NAME}`)).toHaveFocus()
  })

  it('leaves focus where the person has gone meanwhile', async () => {
    const api = await open([job(1, [HEARD])])
    await user.click(button(`Correct ${HEARD_NAME}`))
    const go = api.hold()
    await user.click(button(`Save ${HEARD_NAME}`))
    await user.click(screen.getByLabelText('elsewhere'))

    go()
    await settle()

    expect(button(`Correct ${HEARD_NAME}`)).toBeInTheDocument()
    expect(screen.getByLabelText('elsewhere')).toHaveFocus()
  })
})

describe('removing an update', () => {
  it('asks first, with focus on Keep it, which goes back to Remove', async () => {
    const api = await open([job(1, [HEARD])])

    await user.click(button(`Remove ${HEARD_NAME}`))
    const keep = button(`Keep it: ${HEARD_NAME}`)
    expect(keep).toHaveFocus()
    expect(keep).toHaveAccessibleDescription('Remove this update?')

    await user.click(keep)
    expect(screen.queryByText('Remove this update?')).not.toBeInTheDocument()
    expect(button(`Remove ${HEARD_NAME}`)).toHaveFocus()
    expect(api.asked).toHaveLength(1)
  })

  it('takes it off the list, with focus on the one now in its place, then on the summary', async () => {
    const offer = updateWith({ id: 9, happened_on: '2026-12-16', stage: 'offer' })
    const offerName = `Offer on Dec 16, 2026 for ${JOB}`
    const api = await open([job(1, [offer, SCREEN, HEARD])])

    await user.click(button(`Remove ${offerName}`))
    await user.click(button(`Remove it: ${offerName}`))
    await settle()
    expect(api.asked[1]).toBe('DELETE /1/updates/9')
    expect(button(`Correct ${SCREEN_NAME}`)).toHaveFocus()

    await user.click(button(`Remove ${SCREEN_NAME}`))
    await user.click(button(`Remove it: ${SCREEN_NAME}`))
    await settle()
    expect(said()).toEqual(['Heard back on Dec 2, 2026'])
    expect(screen.getByRole('status')).toHaveTextContent(/^Removed$/)
    expect(button(`Correct ${HEARD_NAME}`)).toHaveFocus()

    await user.click(button(`Remove ${HEARD_NAME}`))
    await user.click(button(`Remove it: ${HEARD_NAME}`))
    await settle()
    expect(said()).toEqual([])
    expect(api.summary.closest('summary')).toHaveFocus()
    expect(api.summary).toHaveTextContent('No updates yet: add one')
  })

  it('is asked about one update at a time, so focus never lands on the answer for another', async () => {
    const api = await open([job(1, [SCREEN, HEARD])])
    await user.click(button(`Remove ${HEARD_NAME}`))

    await user.click(button(`Remove ${SCREEN_NAME}`))
    expect(screen.getAllByText('Remove this update?')).toHaveLength(1)
    expect(button(`Keep it: ${SCREEN_NAME}`)).toHaveFocus()

    await user.click(button(`Remove it: ${SCREEN_NAME}`))
    await settle()
    expect(button(`Correct ${HEARD_NAME}`)).toHaveFocus()
    expect(said()).toEqual(['Heard back on Dec 2, 2026'])
    expect(api.asked.slice(1)).toEqual(['DELETE /1/updates/2'])
  })

  it.each([
    [
      'its answer is lost',
      500,
      'Could not tell whether that was removed. Try again: it is safe to press twice.',
    ],
    ['the sign-in has ended', 401, SIGN_IN_AGAIN],
  ])('keeps the question open when %s, and says so beside it', async (_why, status, sentence) => {
    const api = await open([job(1, [HEARD])])
    await user.click(button(`Remove ${HEARD_NAME}`))
    api.refuse(status, { detail: 'no' })

    await user.click(button(`Remove it: ${HEARD_NAME}`))
    await settle()

    expect(within(first()).getByRole('alert')).toHaveTextContent(sentence)
    expect(button(`Remove it: ${HEARD_NAME}`)).toHaveFocus()
    expect(said()).toHaveLength(1)
  })

  it('says that the job is no longer marked, and reads the list without it', async () => {
    const api = await open([job(1, [SCREEN, HEARD]), job(2)])
    await user.click(button(`Remove ${HEARD_NAME}`))
    api.remove(1)
    api.refuse(404, { detail: 'no such mark' })

    await user.click(button(`Remove it: ${HEARD_NAME}`))
    await settle()

    expect(screen.getByRole('status')).toHaveTextContent(
      /^This job is no longer marked as one you applied to\.$/,
    )
    expect(screen.queryByRole('heading', { level: 3, name: 'Job 1' })).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 2 })).toHaveFocus()
  })
})

it('puts focus on the title of the next job after an undo, not inside its closed updates', async () => {
  await open([job(1), job(2, [HEARD])])

  await user.click(button(`Undo the mark on ${JOB}`))
  await settle()

  expect(screen.getByRole('heading', { level: 3, name: 'Job 2' })).toHaveFocus()
})

describe('undoing an application that has updates', () => {
  const UNDO = `Undo the mark on ${JOB}`
  const YES = `Undo it: the mark on ${JOB}`
  const KEEP = `Keep it: the mark on ${JOB}`
  const BOTH = 'Undo this application? Its 2 updates go with it.'
  const ONE = 'Undo this application? Its 1 update goes with it.'

  it('asks first, saying how many would go, and Keep it goes back to Undo', async () => {
    const api = await open([job(1, [SCREEN, HEARD])])

    await user.click(button(UNDO))
    expect(button(KEEP)).toHaveFocus()
    expect(button(KEEP)).toHaveAccessibleDescription(BOTH)

    await user.click(button(KEEP))
    expect(screen.queryByText(BOTH)).not.toBeInTheDocument()
    expect(button(UNDO)).toHaveFocus()
    expect(api.asked).toHaveLength(1)
  })

  it('tells the service the number it said, and goes on to the next job', async () => {
    const api = await open([job(1, [SCREEN, HEARD]), job(2, [HEARD])])

    await user.click(button(UNDO))
    await user.click(button(YES))
    await settle()

    expect(api.asked[1]).toBe('DELETE /1?losing=2')
    expect(screen.queryByRole('heading', { level: 3, name: 'Job 1' })).not.toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent(/^Undone$/)
    expect(screen.getByRole('heading', { level: 3, name: 'Job 2' })).toHaveFocus()
  })

  it('is asked about afresh when the job is applied to again', async () => {
    const api = await open([job(1, [SCREEN, HEARD])])
    await user.click(button(UNDO))
    await user.click(button(YES))
    await settle()

    api.add(job(1, [HEARD]))
    comeBack()
    await settle()

    expect(button(UNDO)).toBeInTheDocument()
    expect(screen.queryByText(BOTH)).not.toBeInTheDocument()
  })

  it('asks with the number the service gives when the page knew of none', async () => {
    const api = await open([job(1)])
    api.update(1, [HEARD])

    await user.click(button(UNDO))
    await settle()

    expect(api.asked.slice(1)).toEqual(['DELETE /1', 'GET ?kind=applied&offset=0'])
    expect(screen.getByRole('status')).toHaveTextContent(
      'Nothing was undone: this application has 1 update.',
    )
    expect(button(KEEP)).toHaveFocus()
    expect(button(KEEP)).toHaveAccessibleDescription(ONE)
    // Read again, to show what would go.
    expect(said()).toEqual(['Heard back on Dec 2, 2026'])

    await user.click(button(YES))
    await settle()
    expect(api.asked[3]).toBe('DELETE /1?losing=1')
    expect(screen.getByText(/^None yet\./)).toBeInTheDocument()
  })

  it('asks again, with focus back on Keep it, when more were added since it asked', async () => {
    const api = await open([job(1, [HEARD])])
    await user.click(button(UNDO))
    expect(screen.getByText(ONE)).toBeVisible()
    api.update(1, [SCREEN, HEARD])

    await user.click(button(YES))
    await settle()

    expect(screen.queryByText(ONE)).not.toBeInTheDocument()
    expect(screen.getByText(BOTH)).toBeVisible()
    expect(button(KEEP)).toHaveFocus()
    await user.click(button(YES))
    await settle()
    expect(api.asked.filter((one) => one.startsWith('DELETE'))).toEqual([
      'DELETE /1?losing=1',
      'DELETE /1?losing=2',
    ])
  })

  it('keeps the question open when the undo fails, and says so beside it', async () => {
    const api = await open([job(1, [HEARD])])
    await user.click(button(UNDO))
    api.fail()

    await user.click(button(YES))
    await settle()

    expect(within(first()).getByRole('alert')).toHaveTextContent(
      'That is not undone yet. Try again.',
    )
    expect(button(YES)).toHaveFocus()
  })

  it('asks with the number there is when the undo failed and updates were added since', async () => {
    const api = await open([job(1)])
    api.update(1, [HEARD])
    api.fail()

    await user.click(button(UNDO))
    await settle()

    expect(screen.getByRole('status')).toHaveTextContent(
      'Nothing was undone: this application has 1 update.',
    )
    expect(button(KEEP)).toHaveAccessibleDescription(ONE)
    expect(button(KEEP)).toHaveFocus()
    expect(said()).toEqual(['Heard back on Dec 2, 2026'])
  })

  it('takes the question away once an update changes the number it names', async () => {
    await open([job(1, [HEARD])])
    await user.click(button(UNDO))

    await fill('Offer')
    await user.click(button(ADD))
    await settle()

    expect(screen.queryByText(ONE)).not.toBeInTheDocument()
    await user.click(button(UNDO))
    expect(screen.getByText(BOTH)).toBeVisible()
  })
})

describe('a note not sent yet, when the list is read again', () => {
  const note = () => form().getByLabelText('Note (optional)')

  /** The panel with Job 1 the last of the page shown, and a note typed on it. */
  async function typedOnTheLast(more: Mark[] = []) {
    const api = marksService([job(2), job(1), ...more])
    render(<MarksPanel kind="applied" />)
    await screen.findByText(/^Showing/)
    await user.click(within(first()).getByText(/^No updates/))
    await user.type(note(), 'Call the harbour office')
    api.asked.length = 0
    return api
  }

  it('stays in its form when newer jobs move its own past those shown', async () => {
    const api = await typedOnTheLast()
    for (const id of [3, 4, 5]) {
      api.add(job(id))
    }

    comeBack()
    await settle()

    expect(note()).toHaveValue('Call the harbour office')
    expect(screen.getByText('Showing 5 of 5.')).toBeVisible()
  })

  it('has no more of the list shown once it is taken out, or was never typed', async () => {
    const api = await typedOnTheLast()
    await user.clear(note())
    api.add(job(3))

    comeBack()
    await settle()

    expect(screen.queryByRole('heading', { level: 3, name: 'Job 1' })).not.toBeInTheDocument()
    expect(screen.getByText('Showing 2 of 3.')).toBeVisible()
  })

  it('stays with a job no longer marked, and lengthens no list', async () => {
    const api = await typedOnTheLast([job(6), job(7), job(8)])
    api.remove(1)

    comeBack()
    await settle()
    expect(screen.getByRole('heading', { level: 3, name: 'Job 1' })).toBeVisible()
    expect(screen.getByText(/^This job is not in this list any more/)).toBeVisible()
    expect(screen.getByText('Showing 2 of 4.')).toBeVisible()

    api.asked.length = 0
    comeBack()
    await settle()
    expect(api.asked).toEqual(['GET ?kind=applied&offset=0', 'GET ?kind=applied&offset=2'])
  })

  const UNDO = `Undo the mark on ${JOB}`
  const NOT_SAVED =
    'What you typed beside this job is not saved. Save it, cancel it or take it out first.'
  const refusal = () => within(first()).queryByText(NOT_SAVED)

  it('keeps the job when its mark is undone, until the words are taken out', async () => {
    const api = await typedOnTheLast()

    await user.click(button(UNDO))
    await settle()
    expect(note()).toHaveValue('Call the harbour office')
    expect(refusal()).toBeVisible()
    expect(api.asked).toEqual([])

    await user.clear(note())
    expect(refusal()).not.toBeInTheDocument()
    await user.click(button(UNDO))
    await settle()
    expect(api.asked[0]).toBe('DELETE /1')
    expect(screen.queryByRole('heading', { level: 3, name: 'Job 1' })).not.toBeInTheDocument()
  })

  it('keeps the job when words are typed after Undo has asked about its updates', async () => {
    const api = await open([job(1, [HEARD])])
    await user.click(button(UNDO))
    await user.type(note(), 'Call the harbour office')

    await user.click(button(`Undo it: the mark on ${JOB}`))
    await settle()
    expect(note()).toHaveValue('Call the harbour office')
    expect(refusal()).toBeVisible()
    expect(api.asked).toHaveLength(1)

    await user.click(button(`Keep it: the mark on ${JOB}`))
    expect(refusal()).not.toBeInTheDocument()
  })

  it('says why its mark is not undone until the last of its forms holds no words', async () => {
    await open([job(1, [HEARD])])
    await user.click(button(`Correct ${HEARD_NAME}`))
    await fill('Heard back', undefined, 'By phone', form(`Correct ${HEARD_NAME}`))
    await user.type(note(), 'Call the harbour office')
    await user.click(button(UNDO))

    await user.clear(note())
    expect(refusal()).toBeVisible()
    await user.click(button(`Cancel correcting ${HEARD_NAME}`))
    expect(refusal()).not.toBeInTheDocument()
  })

  it('no longer says why once another job is given an update', async () => {
    await open([job(1), job(2)])
    await user.type(note(), 'Call the harbour office')
    await user.click(button(UNDO))
    expect(refusal()).toBeVisible()

    await user.click(screen.getAllByText(/^No updates/)[1] as HTMLElement)
    const name = 'Add an update on Job 2, Ottermere Example, Remote'
    await fill('Offer', undefined, undefined, within(screen.getByRole('form', { name })))
    await user.click(screen.getByRole('button', { name }))
    await settle()
    expect(refusal()).not.toBeInTheDocument()
    expect(note()).toHaveValue('Call the harbour office')
  })
})
