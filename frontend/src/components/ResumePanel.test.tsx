import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import type {
  ResumeBody,
  UploadedBody,
  UploadRefusalBody,
} from '../api/resume.ts'
import type { ResumeTextBody } from '../api/resumeText.ts'
import { ResumePanel } from './ResumePanel.tsx'

// Clerk replaced by a stand-in that hands out a session token, so no test
// reaches Clerk's servers.
const clerk = vi.hoisted(() => ({
  getToken: vi.fn<() => Promise<string | null>>(),
}))

vi.mock('@clerk/react', () => ({
  useAuth: () => ({ isLoaded: true, isSignedIn: true, getToken: clerk.getToken }),
}))

const SESSION_TOKEN = 'header.payload.signature'
const LARGEST = 5 * 1024 * 1024

const LOADING = 'Loading your resume…'
const NOT_LOADED = 'Could not load your resume.'
const NONE_YET = 'No resume yet'
const UPLOADING = 'Uploading and reading your resume…'
const UPLOADED = 'Resume uploaded'
const REMOVING = 'Removing your resume…'
const REMOVED = 'Resume removed'
const TOO_LARGE = 'A resume can be at most 5 MB'
const NOT_A_PDF = 'That file is not a PDF'
const TEXT_ALONE_IS_KEPT = 'The service keeps the text of your resume, not the file.'
const COPIES_STAY =
  'Removing or replacing it leaves any copy in your interview, briefs and tailored resumes until ' +
  'you delete those, and what your profile took from it.'
const CHOOSE_FIRST = 'Choose a PDF first'
const NOT_UPLOADED = 'Could not upload your resume'
const NOT_UPLOADED_YET = 'Your resume is not uploaded yet. Try again.'
const UPLOAD_UNSURE =
  'Could not tell whether your resume was uploaded. Try again: it is safe to upload it twice.'
const READING_BUSY = 'The service is busy reading resumes. Try again in a minute.'
const NOT_REMOVED_YET = 'Your resume is not removed yet. Try again.'
const REMOVAL_UNSURE =
  'Could not tell whether your resume was removed. Try again: it is safe to press twice.'
const NOT_READ = 'Could not read that file; choose it again'
const SIGN_IN_AGAIN = 'The service did not accept your sign-in. Sign in again.'
const TOO_SLOW =
  'Your resume was not uploaded: it took too long to arrive. A smaller file may work.'

const REMOVE_QUESTION =
  'Remove your resume? Its text goes with it, with anything you corrected or typed there.'
const REPLACE_QUESTION =
  'Replace your resume? The new file’s text takes the place of this one, and anything you ' +
  'corrected or typed there is lost.'

const EARLIER = '2026-11-01T09:30:00Z'
const LATER = '2026-11-07T20:29:59.747970Z'

// On one line each, since a display value is matched with its spaces collapsed.
const TEXT_READ = 'Avery Example, Staff Engineer at Example Widgets'
const NEW_TEXT_READ = 'Avery Example, Principal Engineer at Example Widgets'

// The page's own way of writing a time, so the tests hold in any locale and
// time zone they run in.
function shownTime(iso: string): string {
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  }).format(new Date(iso))
}

function held(sizeBytes: number, uploadedAt: string): ResumeBody {
  return { resume: { size_bytes: sizeBytes, uploaded_at: uploadedAt } }
}

// What an upload answers, typed by the upload's own answer.
function recorded(sizeBytes: number, uploadedAt: string): UploadedBody {
  return { resume: { size_bytes: sizeBytes, uploaded_at: uploadedAt } }
}

const NONE = { resume: null } satisfies ResumeBody
const BUSY = {
  detail: 'Resume reading is busy; try again in a minute',
} satisfies UploadRefusalBody
const DATA_DELETED = {
  detail: 'Your data was deleted while this was on its way, so nothing was saved',
} satisfies UploadRefusalBody

// A body the contract allows, typed so it changes when the backend's does.
function answer(
  status: number,
  body: ResumeBody | UploadedBody | UploadRefusalBody,
): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    }),
  )
}

// The answer of what stands before the service, once the sign-in has ended.
function signInEnded(): Promise<Response> {
  return Promise.resolve(new Response('<html>', { status: 401 }))
}

// A connection that dropped before the answer came.
function lostAnswer(): Promise<Response> {
  return Promise.reject(new TypeError('Failed to fetch'))
}

// Each reply once, in order, and then the last again and again.
function inTurn(...replies: Reply[]): Reply {
  return (init) => ((replies.length > 1 ? replies.shift() : replies[0]) ?? lostAnswer)(init)
}

// A request that never answers, and fails the way fetch does when aborted.
function answerOnlyAbort(init?: RequestInit): Promise<Response> {
  return new Promise<Response>((_resolve, reject) => {
    init?.signal?.addEventListener('abort', () => {
      reject(new DOMException('The request was aborted', 'AbortError'))
    })
  })
}

type Reply = (init?: RequestInit) => Promise<Response>

// The resume route answers a read with `read`, an upload and a removal as the
// test says; until a test says, they never answer. The text of the resume, until
// a test says, is there as the service read it.
function service(
  read: Reply,
  answers: { upload?: Reply; remove?: Reply; text?: Reply } = {},
) {
  const fetchMock = vi.fn((url: string, init?: RequestInit) => {
    if (url === '/api/resume/text') {
      return (answers.text ?? (() => textRead(TEXT_READ, EARLIER)))(init)
    }
    if (url !== '/api/resume') {
      return Promise.reject(new TypeError(`unexpected request to ${url}`))
    }
    if (init?.method === 'PUT') {
      return (answers.upload ?? answerOnlyAbort)(init)
    }
    if (init?.method === 'DELETE') {
      return (answers.remove ?? answerOnlyAbort)(init)
    }
    return read(init)
  })
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

function sent(fetchMock: ReturnType<typeof service>, method: string): RequestInit[] {
  return fetchMock.mock.calls
    .map(([, init]) => init)
    .filter((init): init is RequestInit => init?.method === method)
}

function pdf(size: number, name = 'resume.pdf'): File {
  const bytes = new Uint8Array(size)
  bytes.set(new TextEncoder().encode('%PDF-1.7\n'))
  return new File([bytes], name, { type: 'application/pdf' })
}

function chooser(): HTMLInputElement {
  return screen.getByLabelText<HTMLInputElement>('Choose a PDF')
}

// The panel's own status line, not the one its text check holds.
function status(): HTMLElement {
  const check = screen.queryByRole('region', { name: 'Resume text' })
  const lines = screen.getAllByRole('status').filter((line) => check?.contains(line) !== true)
  expect(lines).toHaveLength(1)
  return lines[0] as HTMLElement
}

function textRead(
  text: string,
  uploadedAt: string,
  more: Partial<ResumeTextBody> = {},
): Promise<Response> {
  const body: ResumeTextBody = {
    uploaded_at: uploadedAt,
    state: 'found',
    text,
    checked_at: null,
    corrected: false,
    ...more,
  }
  return Promise.resolve(new Response(JSON.stringify(body), { status: 200 }))
}

async function loaded(): Promise<void> {
  expect(await screen.findByLabelText('Choose a PDF')).toBeInTheDocument()
}

describe('ResumePanel', () => {
  beforeEach(() => {
    clerk.getToken.mockReset()
    clerk.getToken.mockResolvedValue(SESSION_TOKEN)
  })

  afterEach(() => {
    vi.useRealTimers()
    vi.unstubAllGlobals()
  })

  it('says it is loading, then that there is no resume yet', async () => {
    const fetchMock = service(() => answer(200, NONE))

    render(<ResumePanel />)

    expect(screen.getByRole('heading', { level: 2, name: 'Resume' })).toBeInTheDocument()
    expect(screen.getByText(LOADING)).toBeInTheDocument()
    await loaded()
    expect(screen.getByText(NONE_YET)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Upload resume' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Remove resume' })).not.toBeInTheDocument()
    expect(chooser()).toHaveAttribute('accept', 'application/pdf,.pdf')
    // The status line is on the page, empty, so what it later says is announced.
    expect(status()).toHaveTextContent(/^$/)
    const init = fetchMock.mock.calls[0]?.[1]
    expect(new Headers(init?.headers).get('Authorization')).toBe(`Bearer ${SESSION_TOKEN}`)
  })

  it.each([
    [2064, '2 KB'],
    [1023, '1 KB'],
    [1024 * 1024 - 1, '1023 KB'],
    [1024 * 1024, '1.0 MB'],
    [1572864, '1.5 MB'],
    [LARGEST, '5.0 MB'],
  ])('shows a resume of %i bytes as %s, with when it was uploaded', async (size, shown) => {
    service(() => answer(200, held(size, EARLIER)))

    render(<ResumePanel />)
    await loaded()

    expect(screen.getByText(`${shown}, uploaded ${shownTime(EARLIER)}`)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Replace resume' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Remove resume' })).toBeInTheDocument()
  })

  it('says beside the button what keeps the text once the resume is removed', async () => {
    service(() => answer(200, held(2064, EARLIER)))

    render(<ResumePanel />)
    await loaded()

    expect(screen.getByText(COPIES_STAY)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Remove resume' })).toHaveAccessibleDescription(
      COPIES_STAY,
    )
  })

  it('says nothing of removing a resume while there is none', async () => {
    service(() => answer(200, NONE))

    render(<ResumePanel />)
    await loaded()

    expect(screen.queryByText(COPIES_STAY)).not.toBeInTheDocument()
  })

  it.each([
    ['the first upload', NONE],
    ['another', held(2064, EARLIER)],
  ])('says before %s that the file itself is not kept', async (_case, body) => {
    service(() => answer(200, body))

    render(<ResumePanel />)
    await loaded()

    expect(screen.getByText(TEXT_ALONE_IS_KEPT)).toBeInTheDocument()
    // Heard with the chooser too, by someone who goes from control to control.
    expect(chooser()).toHaveAccessibleDescription(TEXT_ALONE_IS_KEPT)
  })

  it('says it could not load the resume when the service does not answer', async () => {
    service(() => Promise.reject(new TypeError('Failed to fetch')))

    render(<ResumePanel />)

    expect(await screen.findByText(NOT_LOADED)).toBeInTheDocument()
    expect(screen.queryByLabelText('Choose a PDF')).not.toBeInTheDocument()
  })

  it('offers to read the resume again, holding Retry while it does, then moves focus to the heading', async () => {
    let answerRead: (response: Response) => void = () => {}
    const fetchMock = service(
      inTurn(
        lostAnswer,
        () =>
          new Promise<Response>((resolve) => {
            answerRead = resolve
          }),
      ),
    )
    const user = userEvent.setup()
    render(<ResumePanel />)
    const retry = await screen.findByRole('button', { name: 'Retry resume' })
    // On the page before its words are, for a screen reader to say them.
    const line = status()
    expect(line).toBeEmptyDOMElement()

    await user.click(retry)
    await user.click(retry)

    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(retry).toHaveFocus()
    expect(retry).toHaveAttribute('aria-disabled', 'true')
    expect(line).toHaveTextContent(LOADING)
    expect(screen.queryByText(NOT_LOADED)).not.toBeInTheDocument()
    await act(async () => {
      answerRead(new Response(JSON.stringify(NONE), { status: 200 }))
      await Promise.resolve()
    })
    expect(await screen.findByText(NONE_YET)).toBeInTheDocument()
    expect(retry).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Resume' })).toHaveFocus()
  })

  it('ends with no resume and the upload when Retry finds that it was removed elsewhere', async () => {
    const gone = () =>
      Promise.resolve(new Response(JSON.stringify({ detail: 'No resume uploaded' }), { status: 404 }))
    service(
      inTurn(
        () => answer(200, held(2064, EARLIER)),
        () => answer(200, NONE),
      ),
      { text: gone },
    )
    const user = userEvent.setup()
    render(<ResumePanel />)

    await user.click(await screen.findByRole('button', { name: 'Retry resume text' }))

    expect(await screen.findByText(NONE_YET)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Upload resume' })).toBeInTheDocument()
    expect(screen.queryByRole('region', { name: 'Resume text' })).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Resume' })).toHaveFocus()
  })

  it('keeps the resume on the page when the read that Retry on its text asks for fails', async () => {
    const gone = () =>
      Promise.resolve(new Response(JSON.stringify({ detail: 'No resume uploaded' }), { status: 404 }))
    const fetchMock = service(
      inTurn(() => answer(200, held(2064, EARLIER)), lostAnswer),
      { text: gone },
    )
    const user = userEvent.setup()
    render(<ResumePanel />)

    await user.click(await screen.findByRole('button', { name: 'Retry resume text' }))
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(4)
    })

    expect(await screen.findByText(/^You have no resume any more/)).toBeInTheDocument()
    expect(chooser()).toBeInTheDocument()
    expect(screen.queryByText(NOT_LOADED)).not.toBeInTheDocument()
  })

  it.each([
    ['a file that is not a PDF', new File(['plain'], 'resume.txt'), NOT_A_PDF],
    ['a file that waits for them to say so', pdf(2064), REPLACE_QUESTION],
  ])('finds that the resume was removed elsewhere though Replace is pressed meanwhile with %s', async (_, file, said) => {
    let answerLate: () => void = () => {}
    service(
      inTurn(
        () => answer(200, held(2064, EARLIER)),
        (init) =>
          new Promise<Response>((resolve, reject) => {
            answerLate = () => {
              void answer(200, NONE).then(resolve)
            }
            void answerOnlyAbort(init).catch(reject)
          }),
      ),
      {
        text: () =>
          Promise.resolve(
            new Response(JSON.stringify({ detail: 'No resume uploaded' }), { status: 404 }),
          ),
      },
    )
    const user = userEvent.setup({ applyAccept: false })
    render(<ResumePanel />)
    await user.click(await screen.findByRole('button', { name: 'Retry resume text' }))
    await user.upload(chooser(), file)
    await user.click(screen.getByRole('button', { name: 'Replace resume' }))
    expect(await screen.findByText(said)).toBeInTheDocument()

    answerLate()

    expect(await screen.findByText(NONE_YET)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Upload resume' })).toBeInTheDocument()
    expect(screen.queryByText(REPLACE_QUESTION)).not.toBeInTheDocument()
  })

  it('does not show a removed resume again when a read that was out before is answered late', async () => {
    let answerLate: () => void = () => {}
    service(
      inTurn(
        () => answer(200, held(2064, EARLIER)),
        (init) =>
          new Promise<Response>((resolve, reject) => {
            answerLate = () => {
              void answer(200, held(2064, EARLIER)).then(resolve)
            }
            void answerOnlyAbort(init).catch(reject)
          }),
      ),
      {
        text: () =>
          Promise.resolve(
            new Response(JSON.stringify({ detail: 'No resume uploaded' }), { status: 404 }),
          ),
        remove: () => Promise.resolve(new Response(null, { status: 204 })),
      },
    )
    const user = userEvent.setup()
    render(<ResumePanel />)
    await user.click(await screen.findByRole('button', { name: 'Retry resume text' }))
    await user.click(screen.getByRole('button', { name: 'Remove resume' }))
    await user.click(screen.getByRole('button', { name: 'Remove it: your resume' }))
    expect(await screen.findByText(NONE_YET)).toBeInTheDocument()

    await act(async () => {
      answerLate()
      await new Promise((resolve) => setTimeout(resolve, 20))
    })

    expect(screen.getByText(NONE_YET)).toBeInTheDocument()
  })

  it('uploads the chosen file as it is, holding the button while it goes, then shows it', async () => {
    let answerUpload: (response: Response) => void = () => {}
    const fetchMock = service(() => answer(200, NONE), {
      upload: () =>
        new Promise<Response>((resolve) => {
          answerUpload = resolve
        }),
    })
    const user = userEvent.setup()
    render(<ResumePanel />)
    await loaded()
    const file = pdf(2064)

    await user.upload(chooser(), file)
    await user.click(screen.getByRole('button', { name: 'Upload resume' }))

    expect(await screen.findByText(UPLOADING)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Upload resume' })).toHaveAttribute('aria-disabled', 'true')
    await user.click(screen.getByRole('button', { name: 'Upload resume' }))
    expect(sent(fetchMock, 'PUT')).toHaveLength(1)

    await act(async () => {
      answerUpload(
        new Response(JSON.stringify(recorded(2064, LATER)), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }),
      )
      await Promise.resolve()
    })

    expect(await screen.findByText(UPLOADED)).toBeInTheDocument()
    expect(screen.getByText(`2 KB, uploaded ${shownTime(LATER)}`)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Replace resume' })).toHaveAttribute('aria-disabled', 'false')
    const [init] = sent(fetchMock, 'PUT')
    expect(init?.body).toBe(file)
    const headers = new Headers(init?.headers)
    expect(headers.get('Content-Type')).toBe('application/pdf')
    expect(headers.get('Authorization')).toBe(`Bearer ${SESSION_TOKEN}`)
  })

  it('replaces a resume already there', async () => {
    const fetchMock = service(() => answer(200, held(2064, EARLIER)), {
      upload: () => answer(200, recorded(LARGEST, LATER)),
    })
    const user = userEvent.setup()
    render(<ResumePanel />)
    await loaded()

    await user.upload(chooser(), pdf(LARGEST))
    await user.click(screen.getByRole('button', { name: 'Replace resume' }))

    expect(await screen.findByText(`5.0 MB, uploaded ${shownTime(LATER)}`)).toBeInTheDocument()
    expect(status()).toHaveTextContent(UPLOADED)
    expect(sent(fetchMock, 'PUT')).toHaveLength(1)
  })

  it.each([
    ['a file over 5 MB', () => pdf(LARGEST + 1), TOO_LARGE],
    [
      'a file that does not start as a PDF does',
      () => new File(['GIF89a'], 'resume.pdf', { type: 'application/pdf' }),
      NOT_A_PDF,
    ],
    ['a file shorter than a PDF can be', () => new File(['%PDF'], 'resume.pdf'), NOT_A_PDF],
    ['an empty file', () => new File([], 'resume.pdf'), NOT_A_PDF],
  ])('refuses %s at once, sending nothing', async (_case, file, refusal) => {
    const fetchMock = service(() => answer(200, NONE))
    const user = userEvent.setup()
    render(<ResumePanel />)
    await loaded()

    await user.upload(chooser(), file())
    await user.click(screen.getByRole('button', { name: 'Upload resume' }))

    expect(await screen.findByText(refusal)).toBeInTheDocument()
    expect(sent(fetchMock, 'PUT')).toEqual([])
    expect(screen.getByText(NONE_YET)).toBeInTheDocument()
  })

  it.each([
    ['fails', () => answer(503, { detail: 'down' }), NOT_UPLOADED_YET, EARLIER],
    ['succeeds', () => answer(200, recorded(2064, LATER)), UPLOADED, LATER],
  ])('sends a file chosen while an upload is out when the first %s', async (_case, first, said, shownAt) => {
    let answerFirst: () => void = () => {}
    const fetchMock = service(() => answer(200, held(2064, EARLIER)), {
      upload: () => {
        if (sent(fetchMock, 'PUT').length > 1) {
          return answer(200, recorded(4096, LATER))
        }
        return new Promise<Response>((resolve) => {
          answerFirst = () => {
            void first().then(resolve)
          }
        })
      },
    })
    const user = userEvent.setup()
    render(<ResumePanel />)
    await loaded()
    const second = pdf(4096, 'second.pdf')

    await user.upload(chooser(), pdf(2064, 'first.pdf'))
    await user.click(screen.getByRole('button', { name: 'Replace resume' }))
    await screen.findByText(UPLOADING)
    await user.upload(chooser(), second)
    // Choosing while a request is out leaves its status line alone.
    expect(status()).toHaveTextContent(UPLOADING)
    await act(async () => {
      answerFirst()
      await Promise.resolve()
    })
    expect(await screen.findByText(said)).toBeInTheDocument()
    expect(screen.getByText(`2 KB, uploaded ${shownTime(shownAt)}`)).toBeInTheDocument()
    expect(chooser().files?.[0]).toBe(second)
    await user.click(screen.getByRole('button', { name: 'Replace resume' }))

    expect(await screen.findByText(`4 KB, uploaded ${shownTime(LATER)}`)).toBeInTheDocument()
    const puts = sent(fetchMock, 'PUT')
    expect(puts).toHaveLength(2)
    expect(puts[1]?.body).toBe(second)
  })

  it('says so when the chosen file can no longer be read, sending nothing', async () => {
    const fetchMock = service(() => answer(200, NONE))
    const user = userEvent.setup()
    render(<ResumePanel />)
    await loaded()
    // What a browser does when the file changed or went on disk after it was chosen.
    const changed = pdf(2064)
    changed.slice = () =>
      ({
        arrayBuffer: () => Promise.reject(new DOMException('changed on disk', 'NotReadableError')),
      }) as unknown as Blob

    await user.upload(chooser(), changed)
    await user.click(screen.getByRole('button', { name: 'Upload resume' }))

    expect(await screen.findByText(NOT_READ)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Upload resume' })).toHaveAttribute('aria-disabled', 'false')
    expect(sent(fetchMock, 'PUT')).toEqual([])
  })

  it('asks for a file when Upload is pressed before one is chosen', async () => {
    const fetchMock = service(() => answer(200, NONE))
    const user = userEvent.setup()
    render(<ResumePanel />)
    await loaded()

    await user.click(screen.getByRole('button', { name: 'Upload resume' }))

    expect(status()).toHaveTextContent(CHOOSE_FIRST)
    expect(sent(fetchMock, 'PUT')).toEqual([])
  })

  it.each([
    ['their data went meanwhile', () => answer(409, DATA_DELETED), DATA_DELETED.detail],
    ['reading is busy', () => answer(503, BUSY), READING_BUSY],
    ['the service answered something else', () => answer(503, { detail: 'down' }), NOT_UPLOADED_YET],
    ['the request failed', lostAnswer, NOT_UPLOADED_YET],
    ['the sign-in has ended', signInEnded, SIGN_IN_AGAIN],
    ['the file took too long to arrive', () => answer(408, { detail: 'too slow' }), TOO_SLOW],
  ])('says so when an upload fails because %s, keeping what was there', async (_case, reply, said) => {
    service(() => answer(200, held(2064, EARLIER)), { upload: reply })
    const user = userEvent.setup()
    render(<ResumePanel />)
    await loaded()

    await user.upload(chooser(), pdf(4096))
    await user.click(screen.getByRole('button', { name: 'Replace resume' }))

    expect(await screen.findByText(said)).toBeInTheDocument()
    expect(screen.getByText(`2 KB, uploaded ${shownTime(EARLIER)}`)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Replace resume' })).toHaveAttribute('aria-disabled', 'false')
  })

  it('removes a resume whose text is as it was read without asking, holding the buttons while it goes', async () => {
    let answerRemoval: (response: Response) => void = () => {}
    const fetchMock = service(() => answer(200, held(2064, EARLIER)), {
      remove: () =>
        new Promise<Response>((resolve) => {
          answerRemoval = resolve
        }),
    })
    const user = userEvent.setup()
    render(<ResumePanel />)
    await loaded()

    await user.click(screen.getByRole('button', { name: 'Remove resume' }))

    expect(await screen.findByText(REMOVING)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Remove resume' })).toHaveAttribute('aria-disabled', 'true')
    expect(screen.getByRole('button', { name: 'Replace resume' })).toHaveAttribute('aria-disabled', 'true')
    await user.click(screen.getByRole('button', { name: 'Remove resume' }))
    expect(sent(fetchMock, 'DELETE')).toHaveLength(1)

    await act(async () => {
      answerRemoval(new Response(null, { status: 204 }))
      await Promise.resolve()
    })

    expect(await screen.findByText(REMOVED)).toBeInTheDocument()
    expect(screen.getByText(NONE_YET)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Remove resume' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Upload resume' })).toHaveAttribute('aria-disabled', 'false')
    const [init] = sent(fetchMock, 'DELETE')
    expect(new Headers(init?.headers).get('Authorization')).toBe(`Bearer ${SESSION_TOKEN}`)
  })

  it('leaves focus where the person has moved it while the resume was being removed', async () => {
    let remove: (response: Response) => void = () => {}
    service(() => answer(200, held(2064, EARLIER)), {
      remove: () =>
        new Promise<Response>((resolve) => {
          remove = resolve
        }),
    })
    const user = userEvent.setup()
    render(
      <>
        <ResumePanel />
        <input aria-label="Words" />
      </>,
    )
    await loaded()
    await user.click(screen.getByRole('button', { name: 'Remove resume' }))
    const words = screen.getByRole('textbox', { name: 'Words' })
    await user.type(words, 'mark')

    await act(async () => {
      remove(new Response(null, { status: 204 }))
    })

    expect(await screen.findByText(REMOVED)).toBeInTheDocument()
    expect(words).toHaveFocus()
  })

  it('moves focus to the file chooser once the resume is removed', async () => {
    service(() => answer(200, held(2064, EARLIER)), {
      remove: () => Promise.resolve(new Response(null, { status: 204 })),
    })
    const user = userEvent.setup()
    render(<ResumePanel />)
    await loaded()

    screen.getByRole('button', { name: 'Remove resume' }).focus()
    await user.keyboard('{Enter}')

    expect(await screen.findByText(REMOVED)).toBeInTheDocument()
    expect(chooser()).toHaveFocus()
  })

  it.each([
    ['the service answered something else', () => answer(503, { detail: 'down' }), NOT_REMOVED_YET],
    ['the request failed', lostAnswer, NOT_REMOVED_YET],
    ['the sign-in has ended', signInEnded, SIGN_IN_AGAIN],
  ])('says so when a removal fails because %s, keeping the resume', async (_case, reply, said) => {
    service(() => answer(200, held(2064, EARLIER)), { remove: reply })
    const user = userEvent.setup()
    render(<ResumePanel />)
    await loaded()

    await user.click(screen.getByRole('button', { name: 'Remove resume' }))

    expect(await screen.findByText(said)).toBeInTheDocument()
    expect(screen.getByText(`2 KB, uploaded ${shownTime(EARLIER)}`)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Remove resume' })).toHaveAttribute('aria-disabled', 'false')
  })

  it.each([
    ['on the 500 of a service that kept it', () => Promise.resolve(new Response('{"detail": "down"}', { status: 500 }))],
    ['on a dropped connection', lostAnswer],
  ])('shows the file that was uploaded although its answer was lost, %s', async (_how, reply) => {
    const onChange = vi.fn()
    service(inTurn(() => answer(200, held(2064, EARLIER)), () => answer(200, held(4096, LATER))), {
      upload: reply,
    })
    const user = userEvent.setup()
    render(<ResumePanel onChange={onChange} />)
    await loaded()

    await user.upload(chooser(), pdf(4096))
    await user.click(screen.getByRole('button', { name: 'Replace resume' }))

    expect(await screen.findByText(UPLOADED)).toBeInTheDocument()
    expect(screen.getByText(`4 KB, uploaded ${shownTime(LATER)}`)).toBeInTheDocument()
    expect(chooser().files).toHaveLength(0)
    expect(onChange).toHaveBeenCalledTimes(1)
  })

  it.each([
    ['another file came since', () => answer(200, held(9000, LATER)), NOT_UPLOADED_YET],
    ['the resume is the one before, of the same size', () => answer(200, held(4096, EARLIER)), NOT_UPLOADED_YET],
    ['the resume cannot be read', lostAnswer, UPLOAD_UNSURE],
  ])('does not say that an upload with no answer was made when %s', async (_how, now, said) => {
    service(inTurn(() => answer(200, held(4096, EARLIER)), now), { upload: lostAnswer })
    const user = userEvent.setup()
    render(<ResumePanel />)
    await loaded()

    await user.upload(chooser(), pdf(4096))
    await user.click(screen.getByRole('button', { name: 'Replace resume' }))

    expect(await screen.findByText(said)).toBeInTheDocument()
    expect(screen.getByText(`4 KB, uploaded ${shownTime(EARLIER)}`)).toBeInTheDocument()
  })

  it.each([
    [69_000, TOO_SLOW],
    [68_999, NOT_UPLOADED_YET],
  ])('says whether the line was too slow for an upload that failed after %d ms', async (after, said) => {
    vi.useFakeTimers()
    service(() => answer(200, NONE), {
      upload: () =>
        new Promise<Response>((_resolve, reject) => {
          setTimeout(() => {
            reject(new TypeError('Failed to fetch'))
          }, after)
        }),
    })
    render(<ResumePanel />)
    await act(() => vi.advanceTimersByTimeAsync(0))

    fireEvent.change(chooser(), { target: { files: [pdf(2064)] } })
    fireEvent.click(screen.getByRole('button', { name: 'Upload resume' }))
    await act(() => vi.advanceTimersByTimeAsync(after))

    expect(status()).toHaveTextContent(said)
  })

  it.each([
    ['gone', () => answer(200, NONE), REMOVED, NONE_YET],
    ['unreadable', lostAnswer, REMOVAL_UNSURE, `2 KB, uploaded ${shownTime(EARLIER)}`],
  ])('reads the resume after a removal with no answer, before it speaks: it is %s', async (_how, now, said, shown) => {
    service(inTurn(() => answer(200, held(2064, EARLIER)), now), { remove: lostAnswer })
    const user = userEvent.setup()
    render(<ResumePanel />)
    await loaded()

    await user.click(screen.getByRole('button', { name: 'Remove resume' }))

    expect(await screen.findByText(said)).toBeInTheDocument()
    expect(screen.getByText(shown)).toBeInTheDocument()
  })

  it('gives up on an upload that takes too long, the session token included', async () => {
    vi.useFakeTimers()
    service(() => answer(200, NONE))
    render(<ResumePanel />)
    await act(() => vi.advanceTimersByTimeAsync(0))
    // The session token for the upload never comes.
    clerk.getToken.mockReturnValue(new Promise<string | null>(() => {}))

    fireEvent.change(chooser(), { target: { files: [pdf(2064)] } })
    fireEvent.click(screen.getByRole('button', { name: 'Upload resume' }))
    await act(() => vi.advanceTimersByTimeAsync(104_999))
    expect(status()).toHaveTextContent(UPLOADING)
    await act(() => vi.advanceTimersByTimeAsync(1))

    expect(status()).toHaveTextContent(NOT_UPLOADED)
    expect(screen.getByRole('button', { name: 'Upload resume' })).toHaveAttribute('aria-disabled', 'false')
  })

  it('cancels an upload still going when the panel goes', async () => {
    const fetchMock = service(() => answer(200, NONE))
    const user = userEvent.setup()
    const { unmount } = render(<ResumePanel />)
    await loaded()

    await user.upload(chooser(), pdf(2064))
    await user.click(screen.getByRole('button', { name: 'Upload resume' }))
    await screen.findByText(UPLOADING)
    await act(async () => {
      await Promise.resolve()
    })
    const [init] = sent(fetchMock, 'PUT')
    unmount()

    expect(init?.signal?.aborted).toBe(true)
  })

  it('offers the text check once a resume is held, and none before', async () => {
    service(() => answer(200, NONE), {
      upload: () => answer(200, recorded(2064, LATER)),
      text: () => textRead(TEXT_READ, LATER),
    })
    const user = userEvent.setup()
    render(<ResumePanel />)
    await loaded()
    expect(screen.queryByRole('region', { name: 'Resume text' })).not.toBeInTheDocument()

    await user.upload(chooser(), pdf(2064))
    await user.click(screen.getByRole('button', { name: 'Upload resume' }))

    const check = await screen.findByRole('region', { name: 'Resume text' })
    expect(await within(check).findByLabelText('Your resume’s text')).toHaveValue(TEXT_READ)
  })

  it('reads the text again for a new upload, dropping what was typed for the old file', async () => {
    const fetchMock = service(() => answer(200, held(2064, EARLIER)), {
      upload: () => answer(200, recorded(4096, LATER)),
      text: () =>
        sent(fetchMock, 'PUT').length === 0
          ? textRead(TEXT_READ, EARLIER)
          : textRead(NEW_TEXT_READ, LATER),
    })
    const user = userEvent.setup()
    render(<ResumePanel />)
    await loaded()
    const box = await screen.findByLabelText<HTMLTextAreaElement>('Your resume’s text')
    await screen.findByDisplayValue(TEXT_READ)
    fireEvent.change(box, { target: { value: 'typed for the old file' } })

    await user.upload(chooser(), pdf(4096))
    await user.click(screen.getByRole('button', { name: 'Replace resume' }))
    await user.click(await screen.findByRole('button', { name: 'Replace it: your resume' }))

    expect(await screen.findByDisplayValue(NEW_TEXT_READ)).toBe(
      screen.getByLabelText('Your resume’s text'),
    )
    expect(screen.queryByText(REPLACE_QUESTION)).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Replace resume' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Resume' })).toHaveFocus()
    expect(screen.queryByDisplayValue('typed for the old file')).not.toBeInTheDocument()
    const textReads = fetchMock.mock.calls.filter(([url]) => url === '/api/resume/text')
    expect(textReads).toHaveLength(2)
  })

  // What the person may have put into the text, and how the panel hears of it.
  const OWN_WORDS: [string, () => Promise<Response>, string | null][] = [
    ['corrected and saved', () => textRead(TEXT_READ, EARLIER, { corrected: true }), null],
    ['typed and not saved', () => textRead(TEXT_READ, EARLIER), 'typed for the old file'],
    ['perhaps corrected, the text having not loaded', lostAnswer, null],
  ]

  it.each(OWN_WORDS)('asks before a removal that would lose words %s', async (_how, text, typed) => {
    const fetchMock = service(() => answer(200, held(2064, EARLIER)), {
      text,
      remove: () => Promise.resolve(new Response(null, { status: 204 })),
    })
    const user = userEvent.setup()
    render(<ResumePanel />)
    await loaded()
    if (typed !== null) {
      fireEvent.change(await screen.findByLabelText('Your resume’s text'), {
        target: { value: typed },
      })
    }

    await user.click(screen.getByRole('button', { name: 'Remove resume' }))

    expect(screen.getByText(REMOVE_QUESTION)).toBeInTheDocument()
    expect(sent(fetchMock, 'DELETE')).toHaveLength(0)
    const keep = screen.getByRole('button', { name: 'Keep it: your resume' })
    expect(keep).toHaveFocus()
    await user.click(keep)
    expect(screen.queryByText(REMOVE_QUESTION)).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Resume' })).toHaveFocus()
    expect(sent(fetchMock, 'DELETE')).toHaveLength(0)

    await user.click(screen.getByRole('button', { name: 'Remove resume' }))
    await user.click(screen.getByRole('button', { name: 'Remove it: your resume' }))

    expect(await screen.findByText(REMOVED)).toBeInTheDocument()
    expect(screen.queryByText(REMOVE_QUESTION)).not.toBeInTheDocument()
    expect(sent(fetchMock, 'DELETE')).toHaveLength(1)
    expect(chooser()).toHaveFocus()
  })

  it.each(OWN_WORDS)('asks before a new file that would lose words %s', async (_how, text, typed) => {
    const fetchMock = service(() => answer(200, held(2064, EARLIER)), {
      text,
      upload: () => answer(503, BUSY),
    })
    const user = userEvent.setup()
    render(<ResumePanel />)
    await loaded()
    if (typed !== null) {
      fireEvent.change(await screen.findByLabelText('Your resume’s text'), {
        target: { value: typed },
      })
    }

    // A file that would be refused is refused with no question.
    await user.upload(chooser(), new File(['GIF89a'], 'resume.pdf', { type: 'application/pdf' }))
    await user.click(screen.getByRole('button', { name: 'Replace resume' }))
    expect(await screen.findByText(NOT_A_PDF)).toBeInTheDocument()
    expect(screen.queryByText(REPLACE_QUESTION)).not.toBeInTheDocument()

    await user.upload(chooser(), pdf(2064))
    await user.click(screen.getByRole('button', { name: 'Replace resume' }))

    expect(await screen.findByText(REPLACE_QUESTION)).toBeInTheDocument()
    expect(status()).toHaveTextContent(/^$/)
    expect(sent(fetchMock, 'PUT')).toHaveLength(0)
    await user.click(screen.getByRole('button', { name: 'Replace it: your resume' }))

    // The question stays after a file that was not taken, to be sent again.
    expect(await screen.findByText(READING_BUSY)).toBeInTheDocument()
    expect(sent(fetchMock, 'PUT')).toHaveLength(1)
    expect(screen.getByRole('button', { name: 'Replace it: your resume' })).toHaveFocus()
  })

  it('holds the text while the resume is being removed, so nothing typed goes with it', async () => {
    let answerRemoval: (response: Response) => void = () => {}
    const fetchMock = service(() => answer(200, held(2064, EARLIER)), {
      remove: () =>
        new Promise<Response>((resolve) => {
          answerRemoval = resolve
        }),
    })
    const user = userEvent.setup()
    render(<ResumePanel />)
    const box = await screen.findByLabelText<HTMLTextAreaElement>('Your resume’s text')

    await user.click(screen.getByRole('button', { name: 'Remove resume' }))
    await user.type(box, 'typed too late')
    await user.click(screen.getByRole('button', { name: 'Save text' }))

    expect(box).toHaveValue(TEXT_READ)
    expect(box).toHaveAttribute('readonly')
    expect(sent(fetchMock, 'PUT')).toHaveLength(0)
    await act(async () => {
      answerRemoval(new Response('{"detail": "down"}', { status: 500 }))
      await Promise.resolve()
    })
    expect(await screen.findByText(NOT_REMOVED_YET)).toBeInTheDocument()
    await user.type(box, '!')
    expect(box).toHaveValue(`${TEXT_READ}!`)
  })

  it('tells the page after an upload, a replacement and a removal, and not when one fails', async () => {
    const onChange = vi.fn()
    let uploads = 0
    let removals = 0
    service(() => answer(200, uploads < 2 ? NONE : held(4096, uploads === 2 ? EARLIER : LATER)), {
      upload: () => {
        uploads += 1
        return uploads === 1
          ? Promise.resolve(new Response('{"detail": "down"}', { status: 500 }))
          : answer(200, recorded(4096, uploads === 2 ? EARLIER : LATER))
      },
      remove: () => {
        removals += 1
        return Promise.resolve(
          removals === 1
            ? new Response('{"detail": "down"}', { status: 500 })
            : new Response(null, { status: 204 }),
        )
      },
    })
    const user = userEvent.setup()
    render(<ResumePanel onChange={onChange} />)
    await loaded()

    await user.upload(chooser(), pdf(4096))
    await user.click(screen.getByRole('button', { name: 'Upload resume' }))
    expect(await screen.findByText(NOT_UPLOADED_YET)).toBeInTheDocument()
    expect(onChange).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: 'Upload resume' }))
    expect(await screen.findByText(`4 KB, uploaded ${shownTime(EARLIER)}`)).toBeInTheDocument()
    expect(onChange).toHaveBeenCalledTimes(1)

    await user.upload(chooser(), pdf(4096))
    await user.click(screen.getByRole('button', { name: 'Replace resume' }))
    expect(await screen.findByText(`4 KB, uploaded ${shownTime(LATER)}`)).toBeInTheDocument()
    expect(onChange).toHaveBeenCalledTimes(2)

    await user.click(screen.getByRole('button', { name: 'Remove resume' }))
    expect(await screen.findByText(NOT_REMOVED_YET)).toBeInTheDocument()
    expect(onChange).toHaveBeenCalledTimes(2)
    await user.click(screen.getByRole('button', { name: 'Remove resume' }))
    expect(await screen.findByText(REMOVED)).toBeInTheDocument()
    expect(onChange).toHaveBeenCalledTimes(3)
  })

  it("tells the page when its text check saves the resume's text", async () => {
    const onChange = vi.fn()
    service(() => answer(200, held(2064, LATER)), {
      text: (init) =>
        textRead(TEXT_READ, LATER, {
          checked_at: init?.method === 'PUT' ? '2026-11-07T21:00:00Z' : null,
        }),
    })
    const user = userEvent.setup()
    render(<ResumePanel onChange={onChange} />)
    const check = await screen.findByRole('region', { name: 'Resume text' })
    await screen.findByDisplayValue(TEXT_READ)

    await user.click(within(check).getByRole('button', { name: 'Save text' }))

    expect(await within(check).findByText('Saved.')).toBeInTheDocument()
    expect(onChange).toHaveBeenCalledTimes(1)
  })
})
