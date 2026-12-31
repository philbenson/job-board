import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { JobDocument } from '../../api/jobDocuments.ts'
import { documentWith } from '../../test/jobDocuments.ts'
import { leadWith } from '../../test/markAnswers.ts'
import { stubFetch } from '../../test/requests.ts'
import { signedIn } from '../../test/signedIn.ts'
import { dayText } from '../wording/dayText.ts'
import { LeadDocuments } from './LeadDocuments.tsx'

vi.mock('@clerk/react', () => ({ useAuth: () => ({ getToken: signedIn }) }))

const OF_HARBOUR = 'on Harbour Engineer, Ottermere Example, Remote'
const COPY_LETTER = 'Copy as text Letter to the harbour crew'

const LET_GO = () => {}
const BESIDE = { onOpen: () => LET_GO, onUnsent: () => LET_GO, onWritten: LET_GO }

const mount = (keeps_documents = true) =>
  render(
    <LeadDocuments lead={leadWith()} listed={{ keeps_documents }} under="h3" beside={BESIDE} />,
  )

const press = (name: string) => userEvent.click(screen.getByRole('button', { name }))

async function open(...documents: JobDocument[]) {
  stubFetch(() => Promise.resolve(Response.json(documents)))
  mount()
  await press(`Show your documents ${OF_HARBOUR}`)
  await screen.findByRole('heading', { name: 'Your documents', level: 4 })
}

beforeEach(() => {
  stubFetch(() => Promise.reject(new TypeError('nothing was to be asked')))
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('LeadDocuments', () => {
  it('offers nothing but to add one where there is none', () => {
    mount(false)

    expect(screen.getAllByRole('button').map((one) => one.textContent)).toEqual(['Add a document'])
    expect(screen.queryByRole('heading')).toBeNull()
  })

  it('shows what each document is beside its title, and its text once it is opened', async () => {
    await open(
      documentWith({ id: 9, kind: 'resume', title: 'Resume for the harbour' }),
      documentWith({ about: 'A draft, not sent.', written_on: '2026-12-18' }),
    )

    expect(screen.getAllByRole('heading', { level: 5 }).map((one) => one.textContent)).toEqual([
      'Resume for the harbour',
      'Letter to the harbour crew',
    ])
    const letter = screen.getByRole('group', { name: 'Letter to the harbour crew' })
    expect(letter).toHaveTextContent(`Cover letter · Written on ${dayText('2026-12-18')}`)
    expect(within(letter).getByText('A draft, not sent.')).toBeVisible()
    const text = within(letter).getByText(/^Dear crew/)
    expect(text).not.toBeVisible()

    await userEvent.click(within(letter).getByText('The text'))
    expect(text).toBeVisible()
    expect(text.textContent).toBe(documentWith().text)
    expect(text).toHaveClass('said')
  })

  it.each([
    ['resume', 'Resume'],
    ['cover-letter', 'Cover letter'],
    ['interview-guide', 'Interview guide'],
    ['notes', 'Notes'],
    ['briefing', 'Briefing'],
  ] as const)('says that a document of the kind %s is: %s', async (kind, said) => {
    await open(documentWith({ kind, title: 'The harbour' }))

    expect(screen.getByText(said)).toBeVisible()
  })

  it('says whose they are, apart from what the service writes, and that no AI model reads them', async () => {
    await open(documentWith())

    expect(
      screen.getByText(
        'Documents here are ones that you bring yourself. They are apart from the brief and the tailored resume that this service can write about a job, and neither takes the place of one. They are sent to no AI model.',
      ),
    ).toBeVisible()
  })

  it('runs nothing that a document holds, and shows it as it was written', async () => {
    const markup = '<img src="x" onerror="alert(1)"><a href="javascript:alert(1)">Read</a>'
    await open(documentWith({ title: markup, about: markup, text: markup }))

    expect(screen.getAllByText(markup)).toHaveLength(3)
    expect(screen.queryByRole('img')).toBeNull()
    expect(screen.queryByRole('link')).toBeNull()
  })

  it('copies the text of one document and nothing else, and says what came of it', async () => {
    const writeText = vi
      .fn<(text: string) => Promise<void>>()
      .mockResolvedValueOnce()
      .mockRejectedValueOnce(new Error('not allowed'))
    await open(
      documentWith({ id: 9, title: 'Resume for the harbour', text: 'Eight years of piers.' }),
      documentWith({ about: 'A draft, not sent.', written_on: '2026-12-18' }),
    )
    vi.stubGlobal('navigator', { clipboard: { writeText } })
    const letter = within(screen.getByRole('group', { name: 'Letter to the harbour crew' }))

    await press(COPY_LETTER)
    expect(writeText).toHaveBeenLastCalledWith('Dear crew,\n\nI keep piers standing.')
    expect(letter.getByRole('status')).toHaveTextContent('Copied.')

    await press(COPY_LETTER)
    expect(letter.getByRole('status')).toBeEmptyDOMElement()
    expect(letter.getByRole('alert')).toHaveTextContent(
      'Could not copy it. Open “The text”, select it and copy that.',
    )
  })

  it('takes back that it was copied before it says so again, so that it is heard again', async () => {
    let answer = () => {}
    const writeText = () =>
      new Promise<void>((resolve) => {
        answer = resolve
      })
    await open(documentWith())
    vi.stubGlobal('navigator', { clipboard: { writeText } })

    for (const _ of [1, 2]) {
      await press(COPY_LETTER)
      expect(screen.queryByText('Copied.')).toBeNull()
      answer()
      expect(await screen.findByText('Copied.')).toBeVisible()
    }
  })

  it('says that there is none any more, and reads them anew each time', async () => {
    await open()
    expect(screen.getByText('You keep no document beside this job any more.')).toBeVisible()

    await press(`Close your documents ${OF_HARBOUR}`)
    stubFetch(() => Promise.resolve(Response.json([documentWith()])))
    await press(`Show your documents ${OF_HARBOUR}`)
    expect(await screen.findByRole('heading', { name: 'Letter to the harbour crew' })).toBeVisible()
  })

  it('says that they could not be loaded', async () => {
    mount()
    await press(`Show your documents ${OF_HARBOUR}`)

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Could not load your documents. Close them and open them again to try.',
    )
  })
})
