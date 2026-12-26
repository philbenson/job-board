import { afterEach, describe, expect, it, vi } from 'vitest'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import type { UploadRefusalBody } from './resume.ts'
import {
  fetchResumeText,
  saveResumeText,
  type CheckedTextBody,
  type ResumeTextBody,
  type TextRefusalBody,
} from './resumeText.ts'

// Microseconds the browser's Date cannot hold, which must go back as they came.
const UPLOADED_AT = '2026-11-07T20:29:59.747970Z'
const CHECKED_AT = '2026-11-07T21:00:00.123456Z'
const TEXT = 'Avery Example\nStaff Engineer, Example Widgets\n\nLed the move to small services.'

const FOUND = {
  uploaded_at: UPLOADED_AT,
  state: 'found',
  text: TEXT,
  checked_at: null,
  corrected: false,
} satisfies ResumeTextBody
const CHECKED = { ...FOUND, checked_at: CHECKED_AT } satisfies ResumeTextBody
const NO_RESUME = { detail: 'No resume uploaded' } satisfies UploadRefusalBody
const REPLACED = {
  detail: 'Your resume was replaced since this text was read',
} satisfies UploadRefusalBody
const TOO_LONG = {
  detail: [
    {
      type: 'resume_text_too_long',
      loc: ['body', 'text'],
      msg: 'The resume text can be at most 15,000 characters',
    },
  ],
} satisfies TextRefusalBody
// A body the contract allows, typed so it changes when the backend's does.
function answer(status: number, body: ResumeTextBody | UploadRefusalBody | TextRefusalBody): Response {
  return answerText(status, JSON.stringify(body))
}

// A body outside the contract, written out on purpose.
function answerText(status: number, text: string): Response {
  return new Response(text, {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function stubFetch(reply: (url: string, init?: RequestInit) => Promise<Response>) {
  const fetchMock = vi.fn(reply)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

afterEach(() => {
  vi.unstubAllGlobals()
})

// The answers that every function here reads alike, whichever route gave them.
const FAILURES = [
  ['a 503', () => answerText(503, '{"detail": "down"}')],
  ['a 500', () => answerText(500, 'Internal Server Error')],
] as const

describe('fetchResumeText', () => {
  it('reads the text from a 200 with the bearer token, keeping the upload time as sent', async () => {
    const fetchMock = stubFetch(() => Promise.resolve(answer(200, CHECKED)))

    const read = await fetchResumeText(signedIn)

    expect(read).toEqual({
      resumeText: {
        uploadedAt: UPLOADED_AT,
        state: 'found',
        text: TEXT,
        checkedAt: new Date(CHECKED_AT),
        corrected: false,
      },
    })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/resume/text')
    expect(init?.method).toBe('GET')
    expect(new Headers(init?.headers).get('Authorization')).toBe(`Bearer ${TOKEN}`)
  })

  it.each(['cut', 'none_found', 'failed', null] as const)(
    'reads the state %s',
    async (state) => {
      const body = { ...FOUND, state, text: state === 'cut' ? TEXT : null } satisfies ResumeTextBody
      stubFetch(() => Promise.resolve(answer(200, body)))

      const read = await fetchResumeText(signedIn)

      expect(read).toMatchObject({ resumeText: { state, checkedAt: null, corrected: false } })
    },
  )

  it.each(FAILURES)('has no answer for %s', async (_case, reply) => {
    stubFetch(() => Promise.resolve(reply()))

    await expect(fetchResumeText(signedIn)).resolves.toBe('not-sent')
  })

  it('reports no resume for a 404', async () => {
    stubFetch(() => Promise.resolve(answer(404, NO_RESUME)))

    await expect(fetchResumeText(signedIn)).resolves.toBe('no resume')
  })

  it('has no answer for a 200 with a body that does not parse', async () => {
    stubFetch(() => Promise.resolve(answerText(200, '{')))

    await expect(fetchResumeText(signedIn)).resolves.toBe('not-sent')
  })

  it.each([
    ['a body that is not an object', '"found"'],
    ['no upload time', JSON.stringify({ ...FOUND, uploaded_at: undefined })],
    ['an upload time that is not a time', JSON.stringify({ ...FOUND, uploaded_at: 'soon' })],
    ['a state it does not know', JSON.stringify({ ...FOUND, state: 'scanned' })],
    ['no state at all', JSON.stringify({ ...FOUND, state: undefined })],
    ['text that is not text', JSON.stringify({ ...FOUND, text: 7 })],
    ['no word of whether it was corrected', JSON.stringify({ ...FOUND, corrected: undefined })],
    ['a check time that is not a time', JSON.stringify({ ...FOUND, checked_at: 'yesterday' })],
  ])('says that the page is too old for a 200 with %s', async (_case, body) => {
    stubFetch(() => Promise.resolve(answerText(200, body)))

    await expect(fetchResumeText(signedIn)).resolves.toBe('page-too-old')
  })
})

describe('saveResumeText', () => {
  it('puts the text and the upload time exactly as read, and reads back what was saved', async () => {
    const fetchMock = stubFetch(() => Promise.resolve(answer(200, CHECKED)))

    const saved = await saveResumeText(signedIn, TEXT, UPLOADED_AT)

    expect(saved).toEqual({
      resumeText: {
        uploadedAt: UPLOADED_AT,
        state: 'found',
        text: TEXT,
        checkedAt: new Date(CHECKED_AT),
        corrected: false,
      },
    })
    const [url, init] = fetchMock.mock.calls[0] ?? []
    expect(url).toBe('/api/resume/text')
    expect(init?.method).toBe('PUT')
    const headers = new Headers(init?.headers)
    expect(headers.get('Authorization')).toBe(`Bearer ${TOKEN}`)
    expect(headers.get('Content-Type')).toBe('application/json')
    const sent: CheckedTextBody = { text: TEXT, uploaded_at: UPLOADED_AT }
    expect(init?.body).toBe(JSON.stringify(sent))
  })

  it('reports replaced for a 409', async () => {
    stubFetch(() => Promise.resolve(answer(409, REPLACED)))

    await expect(saveResumeText(signedIn, TEXT, UPLOADED_AT)).resolves.toBe('replaced')
  })

  it('reports the first rule the text broke for a 422', async () => {
    stubFetch(() => Promise.resolve(answer(422, TOO_LONG)))

    await expect(saveResumeText(signedIn, TEXT, UPLOADED_AT)).resolves.toEqual({
      refused: 'The resume text can be at most 15,000 characters.',
    })
  })

  it.each([
    ['no problems', '{"detail": []}'],
    ['a problem with no message', '{"detail": [{"type": "x", "loc": ["body"]}]}'],
    ['an empty message', '{"detail": [{"type": "x", "loc": ["body"], "msg": ""}]}'],
    ['a body that does not parse', 'Unprocessable'],
  ])('has no answer for a 422 with %s', async (_case, body) => {
    stubFetch(() => Promise.resolve(answerText(422, body)))

    await expect(saveResumeText(signedIn, TEXT, UPLOADED_AT)).resolves.toBe('unknown')
  })

  it.each(FAILURES)('has no answer for %s', async (_case, reply) => {
    stubFetch(() => Promise.resolve(reply()))

    await expect(saveResumeText(signedIn, TEXT, UPLOADED_AT)).resolves.toBe('unknown')
  })

  it('reports no resume for a 404', async () => {
    stubFetch(() => Promise.resolve(answer(404, NO_RESUME)))

    await expect(saveResumeText(signedIn, TEXT, UPLOADED_AT)).resolves.toBe('no resume')
  })

  it('has no answer for a 200 holding no text, which a save never answers', async () => {
    stubFetch(() => Promise.resolve(answer(200, { ...FOUND, text: null })))

    await expect(saveResumeText(signedIn, TEXT, UPLOADED_AT)).resolves.toBe('unknown')
  })
})
