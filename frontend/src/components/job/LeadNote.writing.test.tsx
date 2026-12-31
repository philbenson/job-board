import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { JobNote } from '../../api/jobNotes.ts'
import { MAX_FURTHER_LINKS } from '../../api/serviceLimits.ts'
import { FULL_NOTE, jobNoteWith } from '../../test/jobNotes.ts'
import { asksBeforeLeaving } from '../../test/leaving.ts'
import { leadWith } from '../../test/markAnswers.ts'
import { never, type Reply } from '../../test/requests.ts'
import { signedIn } from '../../test/signedIn.ts'
import { LeadNote } from './LeadNote.tsx'

vi.mock('@clerk/react', () => ({ useAuth: () => ({ getToken: signedIn }) }))

const ON_HARBOUR = 'on Harbour Engineer, Ottermere Example, Remote'
const LINES = { note: 'Met the crew.', own_fit: 4, still_weighing: 'The commute.' }
const REST = /^Pay, office days/

const reply =
  (status: number, body: unknown): Reply =>
  () =>
    Promise.resolve(Response.json(body, { status }))
const lost: Reply = () => Promise.reject(new TypeError('Failed to fetch'))
const kept = (fields: Partial<JobNote> = {}) => reply(200, jobNoteWith(fields))
const refused = (...problems: [(string | number)[], string][]) =>
  reply(422, { detail: problems.map(([at, msg]) => ({ loc: ['body', ...at], msg, type: 'x' })) })

/** The note's routes: each reply once, the last again and again. */
function service({ get, put = [] }: { get: Reply[]; put?: Reply[] }) {
  const fetchMock = vi.fn((_url: string, init?: RequestInit) => {
    const queue = init?.method === 'PUT' ? put : get
    return ((queue.length > 1 ? queue.shift() : queue[0]) ?? never)(init)
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const sent = (fetchMock: ReturnType<typeof service>): JobNote[] =>
  fetchMock.mock.calls
    .filter(([, init]) => init?.method === 'PUT')
    .map(([, init]) => JSON.parse(String(init?.body)) as JobNote)

const LET_GO = () => {}
const beside = {
  onOpen: vi.fn(() => LET_GO),
  onUnsent: vi.fn(() => LET_GO),
  onWritten: vi.fn(),
}

let user: ReturnType<typeof userEvent.setup>
const press = (name: string) => user.click(screen.getByRole('button', { name }))
const form = () => screen.getByRole('form', { name: `Your note ${ON_HARBOUR}` })
const field = (name: string) => within(form()).getByLabelText(name)
const type = async (name: string, text: string) => {
  await user.clear(field(name))
  if (text !== '') {
    await user.type(field(name), text)
  }
}
const save = () => press(`Save: your note ${ON_HARBOUR}`)
const alert = () => within(form()).getByRole('alert')

function mount(noted: boolean) {
  return render(
    <LeadNote
      lead={leadWith()}
      listed={{ still_weighing: null, noted }}
      under="h3"
      beside={beside}
    />,
  )
}

async function write(): Promise<void> {
  mount(false)
  await press(`Write a note ${ON_HARBOUR}`)
  await screen.findByRole('form')
}

async function change(): Promise<void> {
  mount(true)
  await press(`Show your note ${ON_HARBOUR}`)
  await user.click(await screen.findByRole('button', { name: `Change your note ${ON_HARBOUR}` }))
  await screen.findByRole('form')
}

beforeEach(() => {
  user = userEvent.setup()
  vi.clearAllMocks()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('writing a note beside a job', () => {
  it('writes one where there was none, and shows it with focus on its button', async () => {
    const fetchMock = service({ get: [kept()], put: [kept(LINES)] })
    await write()
    expect(field('Note')).toHaveFocus()

    await type('Note', 'Met the crew.')
    await user.selectOptions(field('How well the job fits you'), '4 out of 5')
    await type('Why you are still weighing it', 'The commute.')
    await save()

    expect(await screen.findByText('Met the crew.')).toBeVisible()
    expect(sent(fetchMock)).toEqual([jobNoteWith(LINES)])
    expect(screen.queryByRole('form')).toBeNull()
    expect(screen.getByRole('button', { name: `Close your note ${ON_HARBOUR}` })).toHaveFocus()
    expect(beside.onWritten).toHaveBeenCalledExactlyOnceWith(
      { own_fit: 4, still_weighing: 'The commute.', noted: true },
      'Note saved',
    )
  })

  it('says by the field, once, whom the note is sent to', async () => {
    service({ get: [kept()] })
    await write()

    expect(field('Note')).toHaveAccessibleDescription(
      /^When you ask a question about your leads, the company whose model key you use can be sent this note\./,
    )
    expect(screen.getAllByText(/the company whose model key you use/)).toHaveLength(1)
  })

  it('fills the form from what is kept now, and sends every part of it back', async () => {
    const fetchMock = service({
      get: [kept({ note: 'An older one.' }), reply(200, FULL_NOTE)],
      put: [reply(200, FULL_NOTE)],
    })
    await change()

    expect(field('Note')).toHaveValue(FULL_NOTE.note)
    expect(screen.getByText(REST).closest('details')).toHaveAttribute('open')
    expect(field('Pay you mean to ask for, in US dollars a year')).toHaveValue('210,000')
    expect(field('Whether you would have to move')).toHaveValue('yes')
    expect(field('Questions on the application form')).toHaveValue(
      'Why this harbour?\nWhat did you last repair?',
    )
    expect(field('Day you read the application form')).toHaveValue('2026-12-18')
    expect(field('Name of link 1')).toHaveValue('The harbour plan')

    await type('Note', 'The pier is mended.')
    await save()

    await waitFor(() => {
      expect(sent(fetchMock)).toEqual([{ ...FULL_NOTE, note: 'The pier is mended.' }])
    })
  })

  it('sends each part as it was typed', async () => {
    const fetchMock = service({ get: [kept()], put: [kept()] })
    await write()
    await user.click(screen.getByText(REST))

    await type('Pay you mean to ask for, in US dollars a year', '210,000')
    await type('Pay you asked for, in US dollars a year', '205000')
    await type('Lowest posted pay, in US dollars a year', '180,000')
    await type('Highest posted pay, in US dollars a year', '220,000')
    await type('Days a week in the office', '3')
    await user.selectOptions(field('Whether you would have to move'), 'No')
    await type('Recruiting agency', 'Quayside Example')
    await type('Technologies', 'Go, PostgreSQL')
    await type('Rating as a place to work, from 0 to 5', '4.1')
    await type('How many people gave that rating', '1,234')
    await type('Site that gives that rating', 'Example Ratings')
    await type('Address of that rating', 'https://ratings.example.com/ottermere')
    await type('Questions on the application form', 'Why this harbour?{Enter}{Enter}What next?')
    await type('How many written answers it asks for', '3')
    await type('How many of those are long', '0')
    await type('Name of link 1', 'The harbour plan')
    await type('Address of link 1', 'https://example.com/plan')
    await save()

    await waitFor(() => {
      expect(sent(fetchMock)).toEqual([
        jobNoteWith({
          pay_to_ask: 210_000,
          pay_asked: 205_000,
          posted_pay_low: 180_000,
          posted_pay_high: 220_000,
          office_days: 3,
          must_move: false,
          agency: 'Quayside Example',
          technologies: 'Go, PostgreSQL',
          workplace_rating: {
            score: 4.1,
            given_by: 1_234,
            whose: 'Example Ratings',
            url: 'https://ratings.example.com/ottermere',
          },
          application_form: {
            questions: ['Why this harbour?', 'What next?'],
            written_answers: 3,
            long_answers: 0,
            read_on: null,
          },
          further_links: [{ name: 'The harbour plan', url: 'https://example.com/plan' }],
        }),
      ])
    })
  })

  it('keeps what another tab wrote meanwhile in a part not changed here', async () => {
    const opened = jobNoteWith({ note: 'Met the crew.', own_fit: 2 })
    const now = jobNoteWith({ note: 'Written in another tab.', own_fit: 2, agency: 'Quayside' })
    const fetchMock = service({
      get: [reply(200, opened), reply(200, opened), reply(200, now)],
      put: [reply(200, now)],
    })
    await change()

    await user.selectOptions(field('How well the job fits you'), '5 out of 5')
    await save()

    await waitFor(() => {
      expect(sent(fetchMock)).toEqual([{ ...now, own_fit: 5 }])
    })
  })

  it('leaves a question of two lines as it is while the questions are not changed', async () => {
    const application_form = {
      questions: ['Why this harbour?\nIn a few words.'],
      written_answers: null,
      long_answers: null,
      read_on: null,
    }
    const fetchMock = service({ get: [kept({ application_form })], put: [kept()] })
    await change()

    expect(field('Questions on the application form')).toHaveValue(
      'Why this harbour? In a few words.',
    )
    await type('How many written answers it asks for', '1')
    await save()

    await waitFor(() => {
      expect(sent(fetchMock)).toEqual([
        jobNoteWith({ application_form: { ...application_form, written_answers: 1 } }),
      ])
    })
  })

  it('folds the rest away while none of it holds anything', async () => {
    service({ get: [kept(LINES)] })
    await change()

    expect(screen.getByText(REST).closest('details')).not.toHaveAttribute('open')
  })

  it.each<[(string | number)[], string]>([
    [['note'], 'Note'],
    [['posted_pay_low'], 'Lowest posted pay, in US dollars a year'],
    [[], 'Lowest posted pay, in US dollars a year'],
    [['workplace_rating', 'url'], 'Address of that rating'],
    [['application_form'], 'How many of those are long'],
    [['application_form', 'questions'], 'Questions on the application form'],
    [['application_form', 'questions', 3], 'Questions on the application form'],
  ])('shows a refusal of %j beside its field, open, with what was typed', async (at, name) => {
    service({ get: [kept()], put: [refused([at, 'This cannot be kept'])] })
    await write()
    await type('Note', 'Met the crew.')
    await save()

    await waitFor(() => {
      expect(field(name)).toHaveFocus()
    })
    expect(field(name)).toBeVisible()
    expect(field(name)).toBeInvalid()
    expect(field(name)).toHaveAccessibleDescription(/This cannot be kept\./)
    expect(alert()).toHaveTextContent(`Nothing was saved. Look at: ${name}.`)
    expect(field('Note')).toHaveValue('Met the crew.')
    expect(beside.onWritten).not.toHaveBeenCalled()
  })

  it.each([
    ['Highest posted pay, in US dollars a year', '3,5', 'Give a whole number from 1 to 10,000,000, or clear the field.'],
    ['Days a week in the office', '6', 'Give a whole number from 1 to 5, or clear the field.'],
    ['How many written answers it asks for', 'two', 'Give a whole number from 0 to 100,000,000, or clear the field.'],
    ['Rating as a place to work, from 0 to 5', '5.1', 'Give a number from 0 to 5, such as 4.1, or clear the field.'],
    ['Day you read the application form', '2999-01-01', 'That day is after today. Choose today or a day before it.'],
  ])('sends nothing while %s holds %s', async (name, typed, says) => {
    const fetchMock = service({ get: [kept()] })
    await write()
    await user.click(screen.getByText(REST))
    await type(name, typed)
    await save()

    expect(field(name)).toHaveAccessibleDescription(says)
    expect(sent(fetchMock)).toEqual([])
  })

  it('asks for the rating when only what is said of it is given', async () => {
    const fetchMock = service({ get: [kept()] })
    await write()
    await user.click(screen.getByText(REST))
    await type('Site that gives that rating', 'Example Ratings')
    await save()

    expect(field('Rating as a place to work, from 0 to 5')).toHaveAccessibleDescription(
      'Give the rating too, or clear what is said of it.',
    )
    expect(sent(fetchMock)).toEqual([])
  })

  it('says how much too long a text is', async () => {
    const fetchMock = service({ get: [kept()] })
    await write()
    await user.click(field('Note'))
    await user.paste('a'.repeat(10_002))
    await save()

    expect(field('Note')).toHaveAccessibleDescription(
      /Nothing was saved: the text is 2 characters too long\./,
    )
    expect(sent(fetchMock)).toEqual([])
  })

  it('leaves out a link that was cleared, and marks the right one when another is refused', async () => {
    const links = [1, 2, 3].map((n) => ({ name: `Page ${n}`, url: `https://example.com/${n}` }))
    const fetchMock = service({
      get: [kept({ further_links: links })],
      put: [refused([['further_links', 1, 'url'], 'An address cannot be blank'])],
    })
    await change()

    await type('Name of link 1', '')
    await type('Address of link 1', '')
    await type('Address of link 3', '')
    await save()

    await waitFor(() => {
      expect(field('Address of link 3')).toHaveFocus()
    })
    expect(sent(fetchMock)[0]?.further_links).toEqual([links[1], { name: 'Page 3', url: '' }])
  })

  it('gives room for one link more at a time, up to the most there can be', async () => {
    service({ get: [kept()] })
    await write()
    await user.click(screen.getByText(REST))
    const another = `Add another link: your note ${ON_HARBOUR}`

    for (let row = 2; row <= MAX_FURTHER_LINKS; row++) {
      await press(another)
      expect(field(`Name of link ${row}`)).toHaveFocus()
    }

    expect(screen.queryByRole('button', { name: another })).toBeNull()
  })

  it('cannot tell what came of a save with no answer, and says that it can be sent again', async () => {
    service({ get: [kept()], put: [lost] })
    await write()
    await type('Note', 'Met the crew.')
    await save()

    await waitFor(() => {
      expect(alert()).toHaveTextContent(
        'Could not tell whether your note was saved. Save it again: it is safe to press twice.',
      )
    })
    expect(field('Note')).toHaveValue('Met the crew.')
    expect(beside.onWritten).toHaveBeenCalledExactlyOnceWith(null)
  })

  it.each<[string, Reply[], Reply[], string]>([
    [
      'what is kept now could not be read',
      [kept(), lost],
      [],
      'Your note was not saved. Try again.',
    ],
    [
      'the job is no longer theirs',
      [kept()],
      [reply(404, { detail: 'no such lead' })],
      'That was not saved: this job is no longer among your leads.',
    ],
  ])('says that nothing was saved when %s', async (_why, get, put, says) => {
    const fetchMock = service({ get, put })
    await write()
    await type('Note', 'Met the crew.')
    await save()

    await waitFor(() => {
      expect(alert()).toHaveTextContent(says)
    })
    expect(sent(fetchMock)).toHaveLength(put.length)
    expect(field('Note')).toHaveValue('Met the crew.')
  })

  it('sends nothing for a form with nothing in it', async () => {
    const fetchMock = service({ get: [kept()] })
    await write()
    await save()

    expect(alert()).toHaveTextContent('Nothing was saved: every field is empty.')
    expect(sent(fetchMock)).toEqual([])
  })

  it('shows the note again, and sends nothing, when nothing was changed', async () => {
    const fetchMock = service({ get: [kept(LINES)] })
    await change()
    await save()

    expect(await screen.findByText('Met the crew.')).toBeVisible()
    expect(sent(fetchMock)).toEqual([])
    expect(beside.onWritten).not.toHaveBeenCalled()
  })

  it('says that nothing is kept once every field was cleared', async () => {
    const fetchMock = service({ get: [kept({ note: 'Met the crew.' })], put: [kept()] })
    await change()
    await type('Note', '')
    await save()

    expect(await screen.findByText('You keep nothing beside this job any more.')).toBeVisible()
    expect(sent(fetchMock)).toEqual([jobNoteWith()])
    expect(beside.onWritten).toHaveBeenCalledExactlyOnceWith(
      { own_fit: null, still_weighing: null, noted: false },
      'Note emptied',
    )
  })

  it('goes back on Cancel to the note, or to the offer to write one', async () => {
    service({ get: [kept(LINES)] })
    const { unmount } = mount(true)
    await press(`Show your note ${ON_HARBOUR}`)
    await user.click(await screen.findByRole('button', { name: `Change your note ${ON_HARBOUR}` }))
    await type('Note', 'Not this.')
    await press(`Cancel: your note ${ON_HARBOUR}`)
    expect(screen.getByText('Met the crew.')).toBeVisible()
    expect(screen.getByRole('button', { name: `Close your note ${ON_HARBOUR}` })).toHaveFocus()
    unmount()

    service({ get: [kept()] })
    await write()
    await press(`Cancel: your note ${ON_HARBOUR}`)
    expect(screen.getByRole('button', { name: `Write a note ${ON_HARBOUR}` })).toHaveFocus()
    expect(screen.queryByRole('heading', { name: 'Your note' })).toBeNull()
  })

  it('holds the job while the note is open, and asks before the page is left with words in it', async () => {
    service({ get: [kept()] })
    await write()
    expect(beside.onOpen).toHaveBeenCalled()
    expect(beside.onUnsent).not.toHaveBeenCalled()
    expect(asksBeforeLeaving()).toBe(false)

    await type('Note', 'M')

    expect(beside.onUnsent).toHaveBeenCalled()
    expect(asksBeforeLeaving()).toBe(true)
  })

  it('leaves focus where the person has gone while the save was out', async () => {
    let answer = () => {}
    service({
      get: [kept()],
      put: [
        () =>
          new Promise((resolve) => {
            answer = () => {
              resolve(Response.json(jobNoteWith(LINES)))
            }
          }),
      ],
    })
    render(<input aria-label="elsewhere" />)
    await write()
    await type('Note', 'Met the crew.')
    await save()
    await user.click(screen.getByLabelText('elsewhere'))
    answer()

    expect(await screen.findByRole('button', { name: `Change your note ${ON_HARBOUR}` })).toBeVisible()
    expect(screen.getByLabelText('elsewhere')).toHaveFocus()
  })

  it('sends one save at a time', async () => {
    const fetchMock = service({ get: [kept()], put: [never] })
    await write()
    await type('Note', 'Met the crew.')
    await save()
    await waitFor(() => {
      expect(sent(fetchMock)).toHaveLength(1)
    })
    expect(screen.getByText('Saving your note…')).toBeVisible()

    await save()
    await act(async () => {})
    expect(sent(fetchMock)).toHaveLength(1)
  })

  it('says that the note could not be read to change it, and keeps showing it', async () => {
    service({ get: [kept(LINES), lost] })
    mount(true)
    await press(`Show your note ${ON_HARBOUR}`)
    await user.click(await screen.findByRole('button', { name: `Change your note ${ON_HARBOUR}` }))

    expect(await screen.findByText('Could not load your note. Try again.')).toBeVisible()
    expect(screen.getByText('Met the crew.')).toBeVisible()
    expect(screen.queryByRole('form')).toBeNull()
  })
})

describe('emptying a note', () => {
  const empty = `Empty your note ${ON_HARBOUR}`
  const yes = `Empty it: your note ${ON_HARBOUR}`

  const QUESTION = 'Empty this note? All of it goes, and cannot be brought back.'

  async function ask(put: Reply[], ...later: Reply[]) {
    const fetchMock = service({ get: [reply(200, FULL_NOTE), ...later], put })
    mount(true)
    await press(`Show your note ${ON_HARBOUR}`)
    await user.click(await screen.findByRole('button', { name: empty }))
    return fetchMock
  }

  it('asks first, and sends nothing when the note is to stay', async () => {
    const fetchMock = await ask([])

    expect(await screen.findByText(QUESTION)).toBeVisible()
    const keep = screen.getByRole('button', { name: `Keep it: your note ${ON_HARBOUR}` })
    expect(keep).toHaveFocus()
    await user.click(keep)

    expect(screen.getByRole('button', { name: empty })).toHaveFocus()
    expect(sent(fetchMock)).toEqual([])
  })

  it('asks under what another tab wrote since the note was shown', async () => {
    await ask([], kept({ note: 'Written in another tab.' }))

    expect(await screen.findByText(QUESTION)).toBeVisible()
    expect(screen.getByText('Written in another tab.')).toBeVisible()
    expect(screen.queryByText(FULL_NOTE.note ?? '')).toBeNull()
  })

  it('asks nothing when the note cannot be read, and says so', async () => {
    await ask([], lost)

    expect(await screen.findByText('Could not load your note. Try again.')).toBeVisible()
    expect(screen.queryByText(QUESTION)).toBeNull()
    expect(screen.getByRole('button', { name: empty })).toHaveFocus()
  })

  it('asks nothing when another tab has emptied it', async () => {
    await ask([], kept(), kept())

    expect(await screen.findByText('You keep nothing beside this job any more.')).toBeVisible()
    expect(screen.queryByText(QUESTION)).toBeNull()
    expect(screen.getByRole('button', { name: `Close your note ${ON_HARBOUR}` })).toHaveFocus()
  })

  it('empties every part of it', async () => {
    const fetchMock = await ask([kept()])
    await user.click(await screen.findByRole('button', { name: yes }))

    expect(await screen.findByText('You keep nothing beside this job any more.')).toBeVisible()
    expect(sent(fetchMock)).toEqual([jobNoteWith()])
    expect(beside.onWritten).toHaveBeenCalledExactlyOnceWith(
      { own_fit: null, still_weighing: null, noted: false },
      'Note emptied',
    )
    expect(screen.getByRole('button', { name: `Close your note ${ON_HARBOUR}` })).toHaveFocus()
  })

  it('says beside the question what went wrong, and that it can be asked again', async () => {
    await ask([lost])
    await user.click(await screen.findByRole('button', { name: yes }))

    expect(
      await screen.findByText(
        'Could not tell whether your note was emptied. Try again: it is safe to press twice.',
      ),
    ).toBeVisible()
    expect(screen.getByRole('button', { name: yes })).toBeVisible()
  })
})
