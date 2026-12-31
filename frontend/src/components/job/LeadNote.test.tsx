import { cleanup, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { JobNote } from '../../api/jobNotes.ts'
import { FULL_NOTE, jobNoteWith } from '../../test/jobNotes.ts'
import { leadWith } from '../../test/markAnswers.ts'
import { answerOnlyAbort, stubFetch } from '../../test/requests.ts'
import { signedIn } from '../../test/signedIn.ts'
import { dayText } from '../wording/dayText.ts'
import { LeadNote } from './LeadNote.tsx'

vi.mock('@clerk/react', () => ({ useAuth: () => ({ getToken: signedIn }) }))

const OF_HARBOUR = 'on Harbour Engineer, Ottermere Example, Remote'

const held = () => () => {}

function mount(listed: { still_weighing?: string | null; noted?: boolean } = {}) {
  return render(
    <LeadNote
      lead={leadWith()}
      listed={{ still_weighing: null, noted: true, ...listed }}
      under="h3"
      beside={{ onOpen: held, onUnsent: held, onWritten: () => {} }}
    />,
  )
}

const press = (name: string) =>
  userEvent.click(screen.getByRole('button', { name: `${name} ${OF_HARBOUR}` }))

async function open(note: JobNote): Promise<string[]> {
  stubFetch(() => Promise.resolve(Response.json(note)))
  mount()
  await press('Show your note')
  await screen.findByRole('heading', { name: 'Your note', level: 4 })
  return screen.queryAllByRole('listitem').map((item) => item.textContent)
}

beforeEach(() => {
  stubFetch(() => Promise.reject(new TypeError('nothing was to be asked')))
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('LeadNote', () => {
  it('offers to write one beside a job with no note, and shows nothing else', () => {
    const { container } = mount({ noted: false })

    expect(container).toHaveTextContent(/^Write a note$/)
  })

  it('says why a job is still being weighed before anything is opened', () => {
    mount({ still_weighing: 'The commute.' })

    expect(screen.getByText('Still weighing: The commute.')).toBeVisible()
  })

  it('shows every part of the note in plain words', async () => {
    expect(await open(FULL_NOTE)).toEqual([
      'Your fit 4 out of 5',
      'Still weighing: The commute.',
      'You mean to ask for $210,000 a year',
      'You asked for $205,000 a year',
      'Posted pay $180,000 to $220,000 a year',
      '3 days a week in the office',
      'You would have to move',
      'Recruiting agency: Quayside Example',
      'Technologies: Go, PostgreSQL',
      'Rated 4.1 out of 5 as a place to work, by 1,234 people, on Example Ratings',
      'The application form asks for 3 written answers, 2 of them long',
      `You read the application form on ${dayText('2026-12-18')}`,
      'Why this harbour?',
      'What did you last repair?',
      'The harbour plan',
    ])
    const questions = screen.getByRole('list', { name: 'What the application form asks' })
    expect(within(questions).getAllByRole('listitem')).toHaveLength(2)
    expect(screen.getByRole('link', { name: 'Example Ratings' })).toHaveAttribute(
      'href',
      'https://ratings.example.com/ottermere',
    )
    expect(
      within(screen.getByRole('list', { name: 'Further links' })).getByRole('link'),
    ).toHaveAttribute('href', 'https://example.com/plan')
  })

  it('says when a note goes to a model and whose, and says it of nothing that is not kept', async () => {
    const sent =
      'When you ask a question about your leads, the company whose model key you use can be sent this note. The web addresses in it that begin with https:// or www. are left out. The note is sent to a model for nothing else.'
    await open(jobNoteWith({ note: 'Met the crew.' }))
    expect(screen.getByText(sent)).toBeVisible()

    cleanup()
    await open(jobNoteWith())
    expect(screen.getByText('You keep nothing beside this job any more.')).toBeVisible()
    expect(screen.queryByText(sent)).toBeNull()
  })

  it('keeps the line breaks of the text', async () => {
    await open(FULL_NOTE)

    const text = screen.getByText(/^Met the crew/)
    expect(text.textContent).toBe(FULL_NOTE.note)
    expect(text).toHaveClass('said')
  })

  it.each<[string, Partial<JobNote>, string[]]>([
    ['the text alone', { note: 'Met the crew.' }, []],
    ['one day in the office', { office_days: 1 }, ['1 day a week in the office']],
    ['no move', { must_move: false }, ['You would not have to move']],
    ['the most that it pays', { posted_pay_high: 9_000 }, ['Posted pay up to $9,000 a year']],
    [
      'a rating with nothing more said of it',
      { workplace_rating: { score: 0, given_by: null, whose: null, url: null } },
      ['Rated 0 out of 5 as a place to work'],
    ],
    [
      'a rating of which only its page is known',
      { workplace_rating: { score: 5, given_by: 1, whose: null, url: 'https://example.com/r' } },
      ['Rated 5 out of 5 as a place to work, by 1 person, on this page'],
    ],
    [
      'a form with no long answer',
      { application_form: { questions: null, written_answers: 1, long_answers: 0, read_on: null } },
      ['The application form asks for 1 written answer, none of them long'],
    ],
    [
      'a form of which only the long answers are known',
      { application_form: { questions: null, written_answers: null, long_answers: 2, read_on: null } },
      ['The application form asks for 2 long answers'],
    ],
  ])('says %s, and nothing of what is not kept', async (_what, fields, lines) => {
    expect(await open(jobNoteWith(fields))).toEqual(lines)
  })

  it('never makes a link of an address that a browser would run', async () => {
    const url = 'javascript:alert(1)'
    await open(
      jobNoteWith({
        workplace_rating: { score: 4, given_by: null, whose: 'Example Ratings', url },
        further_links: [{ name: 'The harbour plan', url }],
      }),
    )

    expect(screen.getByText('The harbour plan')).toBeVisible()
    expect(screen.queryByRole('link')).toBeNull()
  })

  it('closes the note, and reads it anew when it is opened again', async () => {
    await open(jobNoteWith({ note: 'Met the crew.' }))

    await press('Close your note')
    expect(screen.queryByText('Met the crew.')).toBeNull()
    expect(screen.getByRole('button')).toHaveFocus()

    stubFetch(() => Promise.resolve(Response.json(jobNoteWith())))
    await press('Show your note')
    expect(await screen.findByText('You keep nothing beside this job any more.')).toBeVisible()
  })

  it('says that a note could not be loaded, and shows it at the next try', async () => {
    mount()
    await press('Show your note')
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Could not load your note. Close it and open it again to try.',
    )

    await press('Close your note')
    stubFetch(() => Promise.resolve(Response.json(jobNoteWith({ note: 'Met the crew.' }))))
    await press('Show your note')
    expect(await screen.findByText('Met the crew.')).toBeVisible()
    expect(screen.getByRole('alert')).toBeEmptyDOMElement()
  })

  it('gives up what it asked for once it is closed', async () => {
    const asked = stubFetch((_url, init) => answerOnlyAbort(init))
    mount()
    await press('Show your note')
    expect(screen.getByRole('status')).toHaveTextContent('Loading your note…')

    await press('Close your note')
    expect(asked.mock.calls[0]?.[1]?.signal?.aborted).toBe(true)
    expect(screen.queryByRole('status')).toBeNull()
  })

  it('gives up what it asked for once its job leaves the list', async () => {
    const asked = stubFetch((_url, init) => answerOnlyAbort(init))
    const { unmount } = mount()
    await press('Show your note')

    unmount()
    expect(asked.mock.calls[0]?.[1]?.signal?.aborted).toBe(true)
  })
})
