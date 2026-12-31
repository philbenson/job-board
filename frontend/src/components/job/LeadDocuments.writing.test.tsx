import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type { DocumentToWrite, JobDocument } from '../../api/jobDocuments.ts'
import { documentWith, LETTER } from '../../test/jobDocuments.ts'
import { asksBeforeLeaving } from '../../test/leaving.ts'
import { leadWith } from '../../test/markAnswers.ts'
import { never, type Reply } from '../../test/requests.ts'
import { signedIn } from '../../test/signedIn.ts'
import { LeadDocuments } from './LeadDocuments.tsx'

vi.mock('@clerk/react', () => ({ useAuth: () => ({ getToken: signedIn }) }))

const ON_HARBOUR = 'on Harbour Engineer, Ottermere Example, Remote'
const NEW = `a new document ${ON_HARBOUR}`
const RESUME = documentWith({ id: 9, kind: 'resume', title: 'Resume for the harbour' })
const ADDED = documentWith({ id: 12, title: 'Tides', kind: 'notes', text: 'High at six.' })
const TYPED: DocumentToWrite = {
  kind: 'notes',
  title: 'Tides',
  about: null,
  written_on: null,
  text: 'High at six.',
}
const ADD_UNSURE =
  'Could not tell whether the document was added. Save it again: it is looked for first, so that it is not added twice.'

const reply =
  (status: number, body: unknown): Reply =>
  () =>
    Promise.resolve(Response.json(body, { status }))
const lost: Reply = () => Promise.reject(new TypeError('Failed to fetch'))
const kept = (...documents: JobDocument[]) => reply(200, documents)
const added = (document = ADDED) => reply(201, document)
const removed: Reply = () => Promise.resolve(new Response(null, { status: 204 }))

type Method = 'GET' | 'POST' | 'PUT' | 'DELETE'

/** The routes of the documents: each reply once, the last of a method again and again. */
function service(replies: Partial<Record<Method, Reply[]>>) {
  const fetchMock = vi.fn((_url: string, init?: RequestInit) => {
    const queue = replies[(init?.method ?? 'GET') as Method] ?? []
    return ((queue.length > 1 ? queue.shift() : queue[0]) ?? never)(init)
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

/** Every request that was to change something, in order. */
const sent = (fetchMock: ReturnType<typeof service>) =>
  fetchMock.mock.calls
    .filter(([, init]) => init?.method !== undefined && init.method !== 'GET')
    .map(([url, init]) => [
      init?.method,
      url.slice('/api/leads/7/documents'.length),
      ...(typeof init?.body === 'string' ? [JSON.parse(init.body) as unknown] : []),
    ])

const LET_GO = () => {}
const beside = {
  onOpen: vi.fn(() => LET_GO),
  onUnsent: vi.fn(() => LET_GO),
  onWritten: vi.fn(),
}

let user: ReturnType<typeof userEvent.setup>
const button = (name: string) => screen.getByRole('button', { name })
const press = (name: string) => user.click(button(name))
const field = (name: string) => within(screen.getByRole('form')).getByLabelText(name)
const alert = () => within(screen.getByRole('form')).getByRole('alert')
const titles = () => screen.getAllByRole('heading', { level: 5 }).map((one) => one.textContent)
const type = async (name: string, text: string) => {
  await user.clear(field(name))
  await user.type(field(name), text)
}

function mount(keeps_documents: boolean) {
  return render(
    <LeadDocuments
      lead={leadWith()}
      listed={{ keeps_documents }}
      under="h3"
      beside={beside}
    />,
  )
}

async function openNew(): Promise<void> {
  mount(false)
  await press(`Add a document ${ON_HARBOUR}`)
  await screen.findByRole('form')
}

async function typeNew(): Promise<void> {
  await user.selectOptions(field('Kind'), 'Notes')
  await type('Title', 'Tides')
  await type('Text', 'High at six.')
}

async function show(): Promise<void> {
  mount(true)
  await press(`Show your documents ${ON_HARBOUR}`)
  await screen.findAllByRole('heading', { level: 5 })
}

async function change(title: string): Promise<void> {
  await show()
  await press(`Change ${title}`)
  await screen.findByRole('form')
}

beforeEach(() => {
  user = userEvent.setup()
  vi.clearAllMocks()
})

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('adding a document beside a job', () => {
  it('adds the first one, and shows it with focus on the button of the documents', async () => {
    const fetchMock = service({ GET: [kept()], POST: [added()] })
    await openNew()
    expect(field('Kind')).toHaveFocus()

    await typeNew()
    await press(`Save: ${NEW}`)

    expect(await screen.findByRole('heading', { name: 'Tides' })).toBeVisible()
    expect(sent(fetchMock)).toEqual([['POST', '', TYPED]])
    expect(screen.queryByRole('form')).toBeNull()
    expect(button(`Close your documents ${ON_HARBOUR}`)).toHaveFocus()
    expect(beside.onWritten).toHaveBeenCalledExactlyOnceWith(
      { keeps_documents: true },
      'Document added',
    )
  })

  it('sends what it is and the day it was written where they are given', async () => {
    const fetchMock = service({ GET: [kept()], POST: [added()] })
    await openNew()
    await typeNew()
    await type('What it is and how it stands', 'A draft, not sent.')
    await type('Day it was written', '2026-12-18')
    await press(`Save: ${NEW}`)

    await waitFor(() => {
      expect(sent(fetchMock)).toEqual([
        ['POST', '', { ...TYPED, about: 'A draft, not sent.', written_on: '2026-12-18' }],
      ])
    })
  })

  it('shows a new one before those there were, which can only be copied meanwhile', async () => {
    service({ GET: [kept(RESUME)], POST: [added()] })
    await show()
    await press(`Add a document ${ON_HARBOUR}`)
    await screen.findByRole('form')

    const resume = within(screen.getByRole('group', { name: 'Resume for the harbour' }))
    expect(resume.getAllByRole('button').map((one) => one.textContent)).toEqual(['Copy as text'])
    expect(screen.queryByRole('button', { name: `Close your documents ${ON_HARBOUR}` })).toBeNull()

    await typeNew()
    await press(`Save: ${NEW}`)
    await waitFor(() => {
      expect(titles()).toEqual(['Tides', 'Resume for the harbour'])
    })
  })

  it('sends nothing until it has a kind, a title and a text', async () => {
    const fetchMock = service({ GET: [kept()] })
    await openNew()
    await press(`Save: ${NEW}`)

    expect(alert()).toHaveTextContent('Nothing was saved. Look at: Kind, Title, and Text.')
    expect(field('Kind')).toHaveFocus()
    expect(field('Kind')).toHaveAccessibleDescription('Choose what kind of document it is.')
    expect(field('Title')).toHaveAccessibleDescription('Give it a title.')
    expect(field('Text')).toHaveAccessibleDescription(/Paste its text\./)
    expect(sent(fetchMock)).toEqual([])
  })

  it.each([
    ['Title', 'a'.repeat(301), '1 character'],
    ['What it is and how it stands', 'a'.repeat(1_002), '2 characters'],
    ['Text', 'a'.repeat(60_003), '3 characters'],
  ])('says how much too long is what %s holds', async (name, text, over) => {
    const fetchMock = service({ GET: [kept()] })
    await openNew()
    await typeNew()
    await user.clear(field(name))
    await user.click(field(name))
    await user.paste(text)
    await press(`Save: ${NEW}`)

    expect(field(name)).toHaveAccessibleDescription(
      new RegExp(`Nothing was saved: the text is ${over} too long\\.`),
    )
    expect(sent(fetchMock)).toEqual([])
  })

  it('refuses a day that is still to come', async () => {
    const fetchMock = service({ GET: [kept()] })
    await openNew()
    await typeNew()
    await type('Day it was written', '2999-01-01')
    await press(`Save: ${NEW}`)

    expect(field('Day it was written')).toHaveAccessibleDescription(
      'That day is after today. Choose today or a day before it.',
    )
    expect(sent(fetchMock)).toEqual([])
  })

  it('shows a refusal beside its field, with what was typed', async () => {
    service({
      GET: [kept()],
      POST: [reply(422, { detail: [{ loc: ['body', 'title'], msg: 'Not that title', type: 'x' }] })],
    })
    await openNew()
    await typeNew()
    await press(`Save: ${NEW}`)

    await waitFor(() => {
      expect(field('Title')).toHaveFocus()
    })
    expect(field('Title')).toHaveAccessibleDescription('Not that title.')
    expect(field('Text')).toHaveValue('High at six.')
    expect(beside.onWritten).not.toHaveBeenCalled()
  })

  it('says in the service’s words that there is no room for one more', async () => {
    const detail = 'This job has 20 documents, the most it can hold. Remove one to add another.'
    service({ GET: [kept(RESUME)], POST: [reply(409, { detail })] })
    await openNew()
    await typeNew()
    await press(`Save: ${NEW}`)

    await waitFor(() => {
      expect(alert()).toHaveTextContent(detail)
    })
    expect(field('Text')).toHaveValue('High at six.')
  })

  it('goes back on Cancel to the offer, or to the documents there are', async () => {
    service({ GET: [kept()] })
    const { unmount } = mount(false)
    await press(`Add a document ${ON_HARBOUR}`)
    await screen.findByRole('form')
    await press(`Cancel: ${NEW}`)
    expect(button(`Add a document ${ON_HARBOUR}`)).toHaveFocus()
    expect(screen.queryByRole('heading')).toBeNull()
    unmount()

    service({ GET: [kept(RESUME)] })
    await show()
    await press(`Add a document ${ON_HARBOUR}`)
    await screen.findByRole('form')
    await press(`Cancel: ${NEW}`)
    expect(button(`Add a document ${ON_HARBOUR}`)).toHaveFocus()
    expect(titles()).toEqual(['Resume for the harbour'])
  })

  it('holds the job while it is open, and asks before the page is left with words in it', async () => {
    service({ GET: [kept()] })
    await openNew()
    expect(beside.onOpen).toHaveBeenCalled()
    expect(beside.onUnsent).not.toHaveBeenCalled()
    expect(asksBeforeLeaving()).toBe(false)

    await type('Title', 'T')

    expect(beside.onUnsent).toHaveBeenCalled()
    expect(asksBeforeLeaving()).toBe(true)
  })

  it('sends one save at a time', async () => {
    const fetchMock = service({ GET: [kept()], POST: [never] })
    await openNew()
    await typeNew()
    await press(`Save: ${NEW}`)
    expect(await screen.findByText('Saving the document…')).toBeVisible()

    await press(`Save: ${NEW}`)
    await act(async () => {})
    expect(sent(fetchMock)).toHaveLength(1)
  })

  it('leaves focus where the person has gone while the save was out', async () => {
    let answer = () => {}
    service({
      GET: [kept()],
      POST: [
        () =>
          new Promise((resolve) => {
            answer = () => {
              resolve(Response.json(ADDED, { status: 201 }))
            }
          }),
      ],
    })
    render(<input aria-label="elsewhere" />)
    await openNew()
    await typeNew()
    await press(`Save: ${NEW}`)
    await user.click(screen.getByLabelText('elsewhere'))
    answer()

    expect(await screen.findByRole('heading', { name: 'Tides' })).toBeVisible()
    expect(screen.getByLabelText('elsewhere')).toHaveFocus()
  })
})

describe('adding a document when no answer comes', () => {
  it('looks for it, and shows it as added when it is there', async () => {
    const fetchMock = service({ GET: [kept(RESUME), kept(RESUME, ADDED)], POST: [lost] })
    await openNew()
    await typeNew()
    await press(`Save: ${NEW}`)

    await waitFor(() => {
      expect(titles()).toEqual(['Tides', 'Resume for the harbour'])
    })
    expect(sent(fetchMock)).toHaveLength(1)
    expect(beside.onWritten).toHaveBeenCalledExactlyOnceWith(
      { keeps_documents: true },
      'Document added',
    )
  })

  it('cannot tell while it is not there, and looks again before it is sent again', async () => {
    const fetchMock = service({ GET: [kept(), kept(), kept(ADDED)], POST: [lost] })
    await openNew()
    await typeNew()
    await press(`Save: ${NEW}`)
    await waitFor(() => {
      expect(alert()).toHaveTextContent(ADD_UNSURE)
    })
    expect(field('Text')).toHaveValue('High at six.')
    expect(beside.onWritten).toHaveBeenCalledExactlyOnceWith(null)

    await press(`Save: ${NEW}`)
    expect(await screen.findByRole('heading', { name: 'Tides' })).toBeVisible()
    expect(sent(fetchMock)).toHaveLength(1)
  })

  it('sends it again once a second look does not find it either', async () => {
    const fetchMock = service({ GET: [kept()], POST: [lost, added()] })
    await openNew()
    await typeNew()
    await press(`Save: ${NEW}`)
    await waitFor(() => {
      expect(alert()).toHaveTextContent(ADD_UNSURE)
    })
    await press(`Save: ${NEW}`)

    expect(await screen.findByRole('heading', { name: 'Tides' })).toBeVisible()
    expect(sent(fetchMock)).toEqual([
      ['POST', '', TYPED],
      ['POST', '', TYPED],
    ])
  })

  it('sends nothing while it cannot look', async () => {
    const fetchMock = service({ GET: [kept(), lost], POST: [lost] })
    await openNew()
    await typeNew()
    for (const _ of [1, 2]) {
      await press(`Save: ${NEW}`)
      await waitFor(() => {
        expect(alert()).toHaveTextContent(ADD_UNSURE)
      })
    }

    expect(sent(fetchMock)).toHaveLength(1)
  })

  it('puts words typed since in the place of the one that it finds', async () => {
    const corrected = { ...ADDED, title: 'Tides of June' }
    const fetchMock = service({
      GET: [kept(), kept(), kept(ADDED)],
      POST: [lost],
      PUT: [reply(200, corrected)],
    })
    await openNew()
    await typeNew()
    await press(`Save: ${NEW}`)
    await waitFor(() => {
      expect(alert()).toHaveTextContent(ADD_UNSURE)
    })
    await type('Title', 'Tides of June')
    await press(`Save: ${NEW}`)

    expect(await screen.findByRole('heading', { name: 'Tides of June' })).toBeVisible()
    expect(sent(fetchMock)).toEqual([
      ['POST', '', TYPED],
      ['PUT', '/12', { ...TYPED, title: 'Tides of June' }],
    ])
  })

  it('knows it by the later words too, when no answer comes to those', async () => {
    const later = { ...ADDED, title: 'Tides of June' }
    const fetchMock = service({
      GET: [kept(), kept(), kept(ADDED), kept(later)],
      POST: [lost],
      PUT: [lost, reply(200, { ...later, title: 'Tides of July' })],
    })
    await openNew()
    await typeNew()
    for (const title of ['Tides', 'Tides of June']) {
      await type('Title', title)
      await press(`Save: ${NEW}`)
      await waitFor(() => {
        expect(alert()).toHaveTextContent(ADD_UNSURE)
      })
    }
    await type('Title', 'Tides of July')
    await press(`Save: ${NEW}`)

    expect(await screen.findByRole('heading', { name: 'Tides of July' })).toBeVisible()
    expect(sent(fetchMock).map(([method]) => method)).toEqual(['POST', 'PUT', 'PUT'])
  })

  it('does not take an earlier one that arrived late for the one just sent', async () => {
    const fetchMock = service({ GET: [kept(), kept(), kept(), kept(ADDED)], POST: [lost] })
    await openNew()
    await typeNew()
    for (const title of ['Tides', 'Tides of June']) {
      await type('Title', title)
      await press(`Save: ${NEW}`)
      await waitFor(() => {
        expect(alert()).toHaveTextContent(ADD_UNSURE)
      })
    }

    expect(field('Title')).toHaveValue('Tides of June')
    expect(beside.onWritten).toHaveBeenLastCalledWith(null)
    expect(sent(fetchMock).map(([method]) => method)).toEqual(['POST', 'POST'])
  })

  it('finds the one to save before an earlier one, when both arrived late', async () => {
    const later = { ...ADDED, id: 13, title: 'Tides of June' }
    const fetchMock = service({
      GET: [kept(), kept(), kept(), kept(), kept(ADDED, later)],
      POST: [lost],
    })
    await openNew()
    await typeNew()
    for (const title of ['Tides', 'Tides of June']) {
      await type('Title', title)
      await press(`Save: ${NEW}`)
      await waitFor(() => {
        expect(alert()).toHaveTextContent(ADD_UNSURE)
      })
    }
    await press(`Save: ${NEW}`)

    expect(await screen.findByRole('heading', { name: 'Tides of June' })).toBeVisible()
    expect(sent(fetchMock).map(([method]) => method)).toEqual(['POST', 'POST'])
  })

  it.each([
    ['fails', 500],
    ['is refused', 401],
  ])('cannot tell when the look after it %s, and looks again first', async (_how, status) => {
    const fetchMock = service({
      GET: [kept(), reply(status, { detail: 'no' }), kept(ADDED)],
      POST: [lost],
    })
    await openNew()
    await typeNew()
    await press(`Save: ${NEW}`)
    await waitFor(() => {
      expect(alert()).toHaveTextContent(ADD_UNSURE)
    })
    expect(beside.onWritten).toHaveBeenCalledExactlyOnceWith(null)

    await press(`Save: ${NEW}`)
    expect(await screen.findByRole('heading', { name: 'Tides' })).toBeVisible()
    expect(sent(fetchMock)).toHaveLength(1)
  })

  it('takes one that was there before for another, even of the same words', async () => {
    service({ GET: [kept(ADDED)], POST: [lost] })
    await openNew()
    await typeNew()
    await press(`Save: ${NEW}`)

    await waitFor(() => {
      expect(alert()).toHaveTextContent(ADD_UNSURE)
    })
  })

  it('knows its own by the words as the service keeps them', async () => {
    service({
      GET: [kept(), kept(documentWith({ id: 12, kind: 'notes', title: 'Tides', text: 'Six.' }))],
      POST: [lost],
    })
    await openNew()
    await typeNew()
    await type('Title', ' Tides ')
    await user.clear(field('Text'))
    await user.click(field('Text'))
    await user.paste('\nSix.\r\n')
    await press(`Save: ${NEW}`)

    expect(await screen.findByRole('heading', { name: 'Tides' })).toBeVisible()
  })

  it.each<[string, Partial<JobDocument>]>([
    ['kind', { kind: 'briefing' }],
    ['title', { title: 'Tides of June' }],
    ['few words', { about: 'A draft.' }],
    ['day', { written_on: '2026-12-18' }],
    ['text', { text: 'High at seven.' }],
  ])('does not take one of another %s for its own', async (_what, fields) => {
    service({ GET: [kept(), kept({ ...ADDED, ...fields })], POST: [lost] })
    await openNew()
    await typeNew()
    await press(`Save: ${NEW}`)

    await waitFor(() => {
      expect(alert()).toHaveTextContent(ADD_UNSURE)
    })
  })

  it('reads the documents when the person lets it go, since it may be among them', async () => {
    service({ GET: [kept(), kept(), kept(ADDED)], POST: [lost] })
    await openNew()
    await typeNew()
    await press(`Save: ${NEW}`)
    await waitFor(() => {
      expect(alert()).toHaveTextContent(ADD_UNSURE)
    })
    await press(`Cancel: ${NEW}`)

    expect(await screen.findByRole('heading', { name: 'Tides' })).toBeVisible()
    expect(screen.queryByRole('form')).toBeNull()
    expect(button(`Close your documents ${ON_HARBOUR}`)).toHaveFocus()
  })
})

describe('changing a document', () => {
  const LETTER_TITLE = 'Letter to the harbour crew'

  it('fills the form from what is kept now, and sends all of it back', async () => {
    const now = documentWith({ about: 'A draft.', written_on: '2026-12-18' })
    const saved = { ...now, about: 'Sent.' }
    const fetchMock = service({
      GET: [kept(RESUME, documentWith()), kept(RESUME, now)],
      PUT: [reply(200, saved)],
    })
    await change(LETTER_TITLE)
    expect(field('Kind')).toHaveFocus()
    expect(field('Kind')).toHaveValue('cover-letter')
    expect(field('Day it was written')).toHaveValue('2026-12-18')
    expect(field('Text')).toHaveValue(LETTER.text)

    await type('What it is and how it stands', 'Sent.')
    await press(`Save: ${LETTER_TITLE}`)

    expect(await screen.findByText('Sent.')).toBeVisible()
    expect(sent(fetchMock)).toEqual([
      ['PUT', '/3', { ...LETTER, about: 'Sent.', written_on: '2026-12-18' }],
    ])
    expect(titles()).toEqual(['Resume for the harbour', LETTER_TITLE])
    expect(button(`Change ${LETTER_TITLE}`)).toHaveFocus()
    expect(beside.onWritten).toHaveBeenCalledExactlyOnceWith(
      { keeps_documents: true },
      'Document saved',
    )
  })

  it('keeps what another tab wrote meanwhile in a field not changed here', async () => {
    const opened = documentWith()
    const now = documentWith({ text: 'Written in another tab.' })
    const fetchMock = service({
      GET: [kept(opened), kept(opened), kept(now)],
      PUT: [reply(200, now)],
    })
    await change(LETTER_TITLE)
    await type('Title', 'Letter')
    await press(`Save: ${LETTER_TITLE}`)

    await waitFor(() => {
      expect(sent(fetchMock)).toEqual([
        ['PUT', '/3', { ...LETTER, title: 'Letter', text: 'Written in another tab.' }],
      ])
    })
  })

  it('empties what is cleared', async () => {
    const now = documentWith({ about: 'A draft.', written_on: '2026-12-18' })
    const fetchMock = service({ GET: [kept(now)], PUT: [reply(200, documentWith())] })
    await change(LETTER_TITLE)
    await user.clear(field('What it is and how it stands'))
    await user.clear(field('Day it was written'))
    await press(`Save: ${LETTER_TITLE}`)

    await waitFor(() => {
      expect(sent(fetchMock)).toEqual([['PUT', '/3', LETTER]])
    })
  })

  it('shows the document again, and sends nothing, when nothing was changed', async () => {
    const fetchMock = service({ GET: [kept(documentWith())] })
    await change(LETTER_TITLE)
    await press(`Save: ${LETTER_TITLE}`)

    expect(button(`Change ${LETTER_TITLE}`)).toHaveFocus()
    expect(screen.queryByRole('form')).toBeNull()
    expect(sent(fetchMock)).toEqual([])
    expect(beside.onWritten).not.toHaveBeenCalled()
  })

  it('leaves it as it was on Cancel', async () => {
    const fetchMock = service({ GET: [kept(documentWith())] })
    await change(LETTER_TITLE)
    await type('Title', 'Not this')
    await press(`Cancel: ${LETTER_TITLE}`)

    expect(titles()).toEqual([LETTER_TITLE])
    expect(button(`Change ${LETTER_TITLE}`)).toHaveFocus()
    expect(sent(fetchMock)).toEqual([])
  })

  it('says that it has gone, when it was removed before the form could open', async () => {
    service({ GET: [kept(RESUME, documentWith()), kept(RESUME)] })
    await show()
    await press(`Change ${LETTER_TITLE}`)

    expect(await screen.findByText('That document is not there any more.')).toBeVisible()
    expect(screen.queryByRole('form')).toBeNull()
    expect(titles()).toEqual(['Resume for the harbour'])
    expect(button(`Close your documents ${ON_HARBOUR}`)).toHaveFocus()
  })

  it.each<[string, Reply[], Reply[], string, boolean]>([
    [
      'it was removed while it was changed',
      [kept(documentWith()), kept(documentWith()), kept()],
      [],
      'Nothing was saved: this document is not there any more. To keep what you typed, copy it and add a document with it.',
      false,
    ],
    [
      'what is kept now could not be read',
      [kept(documentWith()), kept(documentWith()), lost],
      [],
      'The document was not saved. Try again.',
      false,
    ],
    [
      'no answer came',
      [kept(documentWith())],
      [lost],
      'Could not tell whether the document was saved. Save it again: it is safe to press twice.',
      true,
    ],
  ])('keeps what was typed when %s', async (_why, GET, PUT, says, mayBeMade) => {
    const fetchMock = service({ GET, PUT })
    await change(LETTER_TITLE)
    await type('Title', 'Letter')
    await press(`Save: ${LETTER_TITLE}`)

    await waitFor(() => {
      expect(alert()).toHaveTextContent(says)
    })
    expect(field('Title')).toHaveValue('Letter')
    expect(sent(fetchMock)).toHaveLength(PUT.length)
    expect(beside.onWritten.mock.calls).toEqual(mayBeMade ? [[null]] : [])
  })
})

describe('removing a document', () => {
  const QUESTION = 'Remove this document? It cannot be brought back.'
  const TITLE = 'Resume for the harbour'

  it('asks first, and sends nothing when the document is to stay', async () => {
    const fetchMock = service({ GET: [kept(RESUME)] })
    await show()
    await press(`Remove ${TITLE}`)
    expect(await screen.findByText(QUESTION)).toBeVisible()
    expect(button(`Keep it: ${TITLE}`)).toHaveFocus()

    await press(`Keep it: ${TITLE}`)
    expect(screen.queryByText(QUESTION)).toBeNull()
    expect(button(`Remove ${TITLE}`)).toHaveFocus()
    expect(sent(fetchMock)).toEqual([])
  })

  it('asks under what another tab wrote since the documents were shown', async () => {
    service({ GET: [kept(RESUME), kept({ ...RESUME, about: 'Sent on Monday.' })] })
    await show()
    await press(`Remove ${TITLE}`)

    expect(await screen.findByText(QUESTION)).toBeVisible()
    expect(screen.getByText('Sent on Monday.')).toBeVisible()
  })

  it.each<[string, Reply, string]>([
    ['they cannot be read', lost, 'Could not load your documents. Try again.'],
    ['it is gone', kept(documentWith()), 'That document is not there any more.'],
  ])('asks nothing when %s, and says so', async (_when, read, says) => {
    service({ GET: [kept(RESUME, documentWith()), read] })
    await show()
    await press(`Remove ${TITLE}`)

    expect(await screen.findByText(says)).toBeVisible()
    expect(screen.queryByText(QUESTION)).toBeNull()
    expect(document.body).not.toHaveFocus()
  })

  it('removes one and leaves the others', async () => {
    const fetchMock = service({ GET: [kept(RESUME, documentWith())], DELETE: [removed] })
    await show()
    await press(`Remove ${TITLE}`)
    await user.click(await screen.findByRole('button', { name: `Remove it: ${TITLE}` }))

    await waitFor(() => {
      expect(titles()).toEqual(['Letter to the harbour crew'])
    })
    expect(sent(fetchMock)).toEqual([['DELETE', '/9']])
    expect(button(`Close your documents ${ON_HARBOUR}`)).toHaveFocus()
    expect(beside.onWritten).toHaveBeenCalledExactlyOnceWith(
      { keeps_documents: true },
      'Document removed',
    )
  })

  it('says that there is none any more after the last', async () => {
    service({ GET: [kept(RESUME)], DELETE: [removed] })
    await show()
    await press(`Remove ${TITLE}`)
    await user.click(await screen.findByRole('button', { name: `Remove it: ${TITLE}` }))

    expect(await screen.findByText('You keep no document beside this job any more.')).toBeVisible()
    expect(button(`Add a document ${ON_HARBOUR}`)).toBeVisible()
    expect(beside.onWritten).toHaveBeenCalledExactlyOnceWith(
      { keeps_documents: false },
      'Document removed',
    )
  })

  it('cannot tell what came of one with no answer, and says that it can be asked again', async () => {
    service({ GET: [kept(RESUME)], DELETE: [lost] })
    await show()
    await press(`Remove ${TITLE}`)
    await user.click(await screen.findByRole('button', { name: `Remove it: ${TITLE}` }))

    expect(
      await screen.findByText(
        'Could not tell whether the document was removed. Try again: it is safe to press twice.',
      ),
    ).toBeVisible()
    expect(titles()).toEqual([TITLE])
    expect(beside.onWritten).toHaveBeenCalledExactlyOnceWith(null)
  })
})
