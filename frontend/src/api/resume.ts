import { askWithin } from './askWithin.ts'
import { fieldsOf } from './checks.ts'
import { refusedSentence } from './refusedSentence.ts'
import type { paths } from './schema.ts'

type ReadOperation = paths['/resume']['get']
type UploadOperation = paths['/resume']['put']

/** The resume, or null, as the backend's OpenAPI description defines it. */
export type ResumeBody =
  ReadOperation['responses'][200]['content']['application/json']

/** The resume an upload recorded, as the backend's OpenAPI description defines it. */
export type UploadedBody =
  UploadOperation['responses'][200]['content']['application/json']

/** The backend's answer when it did not take an upload, as its OpenAPI description defines it. */
export type UploadRefusalBody =
  UploadOperation['responses'][409 | 503]['content']['application/json']

/** The signed-in person's resume, as the backend recorded it. */
export type Resume = { sizeBytes: number; uploadedAt: Date }

/** What the backend holds: a resume, or null before the first upload. */
export type Loaded = { kind: 'loaded'; resume: Resume | null }

/** The service is taking or reading other resumes and has no place for this one yet. */
export type Busy = 'busy'

/** The service did not keep the upload, for the reason it gives in a sentence. */
export type UploadRefused = { kind: 'refused'; message: string }

export type ResumeRead = Loaded | 'unavailable' | 'aborted'
export type ResumeUpload =
  | { kind: 'loaded'; resume: Resume }
  | UploadRefused
  | Busy
  | 'unavailable'
  | 'aborted'
export type ResumeRemoval = 'removed' | 'unavailable' | 'aborted'

// Reading answers from one row, as the profile does.
export const RESUME_READ_TIMEOUT_MS = 5_000
// The service gives the file up to 69 seconds to arrive, which is 5 MB on a line of
// about 600 kilobits a second (LONGEST_ARRIVAL_SECONDS in the backend's
// resumes/upload.py). Then it waits up to 15 seconds for a turn to read the text, since
// it reads one file at a time, and reads it for up to 15 more (TURN_WAIT_SECONDS and
// wall_seconds in the backend's resumes/text_reading.py). That is 99, and a few
// are left for the rest of the request.
export const RESUME_UPLOAD_TIMEOUT_MS = 105_000
// Removing takes one row away.
export const RESUME_REMOVE_TIMEOUT_MS = 5_000

// The backend's sentence for the one 503 of its own that an upload can get.
const READING_BUSY_DETAIL = 'Resume reading is busy; try again in a minute'

/**
 * Reads the signed-in person's resume. Resolves to it, or to null before the
 * first upload, only when the service answers exactly 200 with the contract's
 * shape; to "unavailable" for any other answer, a failed request or no answer
 * within RESUME_READ_TIMEOUT_MS; and to "aborted" for the caller's abort. Never
 * rejects.
 */
export function fetchResume(token: string, signal?: AbortSignal): Promise<ResumeRead> {
  return askWithin(RESUME_READ_TIMEOUT_MS, signal, async (requestSignal) => {
    try {
      const response = await fetch('/api/resume', {
        headers: { Authorization: `Bearer ${token}` },
        signal: requestSignal,
      })
      return await loadedFrom<ResumeBody>(response)
    } catch {
      return 'unavailable'
    }
  })
}

/**
 * Sends `file` as the signed-in person's resume, replacing any before it. The
 * file is the request's body as it is, so the browser declares its length,
 * which the service needs. Resolves to the resume as recorded for a 200; to
 * the service's own sentence for a 409, which says that the person's data was
 * deleted meanwhile; to "busy" when the service has no place or no turn for the
 * file; and like fetchResume otherwise, under RESUME_UPLOAD_TIMEOUT_MS. The
 * service's refusals of the file itself are "unavailable": the panel checks the
 * size and the first bytes before it sends, and the refusal of one that arrives
 * too slowly may not reach a browser still sending it. Never rejects.
 */
export function uploadResume(
  token: string,
  // The description gives this body as a string of binary, which is how
  // OpenAPI spells "a file"; the file goes as the body as it is, so this takes
  // the Blob a file input gives rather than that type.
  file: Blob,
  signal?: AbortSignal,
): Promise<ResumeUpload> {
  return askWithin(RESUME_UPLOAD_TIMEOUT_MS, signal, async (requestSignal) => {
    try {
      const response = await fetch('/api/resume', {
        method: 'PUT',
        headers: {
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/pdf',
        },
        body: file,
        signal: requestSignal,
      })
      if (response.status === 503) {
        const detail = fieldsOf<UploadRefusalBody>(await response.json())?.detail
        return detail === READING_BUSY_DETAIL ? 'busy' : 'unavailable'
      }
      if (response.status === 409) {
        const message = refusedSentence(response.status, await response.json())
        return message === null ? 'unavailable' : { kind: 'refused', message }
      }
      const loaded = await loadedFrom<UploadedBody>(response)
      return loaded === 'unavailable' || loaded.resume === null
        ? 'unavailable'
        : { kind: 'loaded', resume: loaded.resume }
    } catch {
      return 'unavailable'
    }
  })
}

/**
 * Removes the signed-in person's resume. Resolves to "removed" for a 204,
 * which the service also answers when there was none; and like fetchResume
 * otherwise, under RESUME_REMOVE_TIMEOUT_MS. Never rejects.
 */
export function removeResume(token: string, signal?: AbortSignal): Promise<ResumeRemoval> {
  return askWithin(RESUME_REMOVE_TIMEOUT_MS, signal, async (requestSignal) => {
    try {
      const response = await fetch('/api/resume', {
        method: 'DELETE',
        headers: { Authorization: `Bearer ${token}` },
        signal: requestSignal,
      })
      return response.status === 204 ? 'removed' : 'unavailable'
    } catch {
      return 'unavailable'
    }
  })
}

// Body names the operation's own answer, so each route's fields are checked
// against its own description.
async function loadedFrom<Body extends ResumeBody | UploadedBody>(
  response: Response,
): Promise<Loaded | 'unavailable'> {
  if (response.status !== 200) {
    return 'unavailable'
  }
  const body: unknown = await response.json()
  if (typeof body !== 'object' || body === null || !('resume' in body)) {
    return 'unavailable'
  }
  // Every field may be missing or of any type until checked; naming the field
  // through the body's type ties it to the backend's name for it.
  const { resume } = body as Record<keyof Body, unknown>
  if (resume === null) {
    return { kind: 'loaded', resume: null }
  }
  if (typeof resume !== 'object') {
    return 'unavailable'
  }
  type Saved = NonNullable<Body['resume']>
  const { size_bytes: size, uploaded_at: uploaded } = resume as Partial<
    Record<keyof Saved, unknown>
  >
  if (typeof size !== 'number' || typeof uploaded !== 'string') {
    return 'unavailable'
  }
  const uploadedAt = new Date(uploaded)
  return Number.isNaN(uploadedAt.getTime())
    ? 'unavailable'
    : { kind: 'loaded', resume: { sizeBytes: size, uploadedAt } }
}
