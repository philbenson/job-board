import { firstProblem } from './refusals.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
import type { paths } from './schema.ts'

type ReadOperation = paths['/resume/text']['get']
type SaveOperation = paths['/resume/text']['put']

/** What reading the resume's text gave, as the backend's OpenAPI description defines it. */
export type ResumeTextBody = ReadOperation['responses'][200]['content']['application/json']

/** The body that saves the person's checked text. */
export type CheckedTextBody = SaveOperation['requestBody']['content']['application/json']

/** The backend's refusal of text that breaks one of its rules. */
export type TextRefusalBody = SaveOperation['responses'][422]['content']['application/json']

/** How reading the file's text went; null for a resume uploaded before the reading. */
export type ReadState = ResumeTextBody['state']

/**
 * The resume's text and the person's check of it. The upload time stays the
 * exact string the backend sent: a save names the upload by it, and a Date
 * would drop its microseconds.
 */
export type ResumeText = {
  uploadedAt: string
  state: ReadState
  text: string | null
  checkedAt: Date | null
}

/** The person has no resume, so there is no text to read or save. */
export type NoResume = 'no resume'

/** A newer file replaced the one this text was read from. */
export type Replaced = 'replaced'

export type TextRead = { resumeText: ResumeText } | NoResume

/** Refused, it comes with the first rule the text broke, quoting none of it. */
export type TextSave = { resumeText: ResumeText } | Refused | Replaced | NoResume

// The backend's cap, MAX_RESUME_TEXT_LENGTH in resumes/text_rules.py, on a tailored
// resume too, which refuses past it.
export const MAX_RESUME_TEXT_LENGTH = 15_000

const STATES: readonly ReadState[] = ['found', 'cut', 'none_found', 'failed', null]

/**
 * Reads the text the upload read from the signed-in person's resume, and
 * their check of it.
 */
export function fetchResumeText(
  getToken: GetToken,
  signal?: AbortSignal,
): Promise<Outcome<TextRead>> {
  return request<TextRead>({
    getToken,
    path: '/resume/text',
    signal,
    read: (status, body) => {
      if (status === 404) {
        return 'no resume'
      }
      const resumeText = status === 200 ? resumeTextFrom(body) : null
      return resumeText && { resumeText }
    },
  })
}

/**
 * Saves `text` as the person's checked text for the upload made at
 * `uploadedAt`, the string fetchResumeText gave; "replaced" when a newer file
 * came since. The text comes back as the backend kept it.
 */
export function saveResumeText(
  getToken: GetToken,
  text: string,
  uploadedAt: string,
  signal?: AbortSignal,
): Promise<Outcome<TextSave>> {
  return request<TextSave>({
    getToken,
    path: '/resume/text',
    method: 'PUT',
    json: { text, uploaded_at: uploadedAt } satisfies CheckedTextBody,
    signal,
    read: (status, body) => {
      switch (status) {
        case 200: {
          const resumeText = resumeTextFrom(body)
          // A save always leaves text behind.
          return resumeText === null || resumeText.text === null ? null : { resumeText }
        }
        case 404:
          return 'no resume'
        case 409:
          return 'replaced'
        case 422: {
          const problem = firstProblem(body)
          return problem && { refused: problem.says }
        }
        default:
          return null
      }
    },
  })
}

function resumeTextFrom(body: unknown): ResumeText | null {
  if (typeof body !== 'object' || body === null) {
    return null
  }
  // Every field may be missing or of any type until checked; naming the field
  // through the body's type ties it to the backend's name for it.
  const {
    uploaded_at: uploadedAt,
    state,
    text,
    checked_at: checked,
  } = body as Partial<Record<keyof ResumeTextBody, unknown>>
  if (
    typeof uploadedAt !== 'string' ||
    Number.isNaN(new Date(uploadedAt).getTime()) ||
    !STATES.includes(state as ReadState) ||
    (text !== null && typeof text !== 'string')
  ) {
    return null
  }
  let checkedAt: Date | null = null
  if (checked !== null) {
    checkedAt = typeof checked === 'string' ? new Date(checked) : new Date(Number.NaN)
    if (Number.isNaN(checkedAt.getTime())) {
      return null
    }
  }
  return { uploadedAt, state: state as ReadState, text, checkedAt }
}
