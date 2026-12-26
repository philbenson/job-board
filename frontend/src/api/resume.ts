import { type Check, fieldsOf, isDate, passes, wholeFrom } from './checks.ts'
import { refusalIn } from './refusals.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
import type { paths } from './schema.ts'
import { LONGEST_ARRIVAL_SECONDS } from './serviceLimits.ts'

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
export type Loaded = { resume: Resume | null }

/** The service is taking or reading other resumes and has no place for this one yet. */
export type Busy = 'busy'

/** The file did not arrive in the time the service gives it, so it was not kept. */
export type TooSlow = 'too slow'

export type ResumeUpload = { resume: Resume } | Refused | Busy | TooSlow

/** How long the service waits for a file. */
export const LONGEST_ARRIVAL_MS = LONGEST_ARRIVAL_SECONDS * 1000
// That is 5 MB on a line of about 600 kilobits a second. Then the service waits up to
// 15 seconds for a turn to read the text, since it reads one file at a time, and reads
// it for up to 15 more (TURN_WAIT_SECONDS and wall_seconds in the backend's
// resumes/text_reading.py). That is 99, and a few are left for the rest of the request.
const UPLOAD_LIMIT_MS = LONGEST_ARRIVAL_MS + 36_000

type ReadingBusyBody = UploadOperation['responses'][503]['content']['application/json']

// The backend's sentence for the one 503 of its own that an upload can get. Its type
// is that sentence, so another wording fails the type check here.
const READING_BUSY_DETAIL: ReadingBusyBody['detail'] = 'Resume reading is busy; try again in a minute'

/** Reads the signed-in person's resume, null before the first upload. */
export function fetchResume(
  getToken: GetToken,
  signal?: AbortSignal,
): Promise<Outcome<Loaded>> {
  return request({
    getToken,
    path: '/resume',
    signal,
    read: (status, body) => (status === 200 ? loadedFrom(body) : null),
  })
}

/**
 * Sends `file` as the signed-in person's resume, replacing any before it. The
 * file is the request's body as it is, so the browser declares its length,
 * which the service needs. Refused when the person's data was deleted
 * meanwhile, and "busy" when the service has no place or no turn for the file.
 * The service's other refusals of the file read as "unknown": the panel checks
 * the size and the first bytes before it sends. "too slow" may read so too,
 * since that answer may not reach a browser still sending.
 */
export function uploadResume(
  getToken: GetToken,
  // The description gives this body as a string of binary, which is how
  // OpenAPI spells "a file"; the file goes as the body as it is, so this takes
  // the Blob a file input gives rather than that type.
  file: Blob,
  signal?: AbortSignal,
): Promise<Outcome<ResumeUpload>> {
  return request<ResumeUpload>({
    getToken,
    path: '/resume',
    method: 'PUT',
    pdf: file,
    signal,
    limitMs: UPLOAD_LIMIT_MS,
    read: (status, body) => {
      switch (status) {
        case 200: {
          const resume = loadedFrom(body)?.resume ?? null
          return resume && { resume }
        }
        case 408:
          return 'too slow'
        case 409:
          return refusalIn(status, body)
        case 503:
          return fieldsOf<ReadingBusyBody>(body)?.detail === READING_BUSY_DETAIL ? 'busy' : null
        default:
          return null
      }
    },
  })
}

/** Removes the signed-in person's resume; "removed" also when there was none. */
export function removeResume(
  getToken: GetToken,
  signal?: AbortSignal,
): Promise<Outcome<'removed'>> {
  return request({
    getToken,
    path: '/resume',
    method: 'DELETE',
    signal,
    read: (status) => (status === 204 ? 'removed' : null),
  })
}

type SavedBody = NonNullable<ResumeBody['resume']> & NonNullable<UploadedBody['resume']>

const CHECKS: Record<keyof SavedBody, Check> = {
  size_bytes: wholeFrom(1, Number.MAX_SAFE_INTEGER),
  uploaded_at: isDate,
}

function loadedFrom(body: unknown): Loaded | null {
  const resume = fieldsOf<ResumeBody & UploadedBody>(body)?.resume
  if (resume === null) {
    return { resume: null }
  }
  if (!passes(resume, CHECKS)) {
    return null
  }
  const saved = resume as SavedBody
  return { resume: { sizeBytes: saved.size_bytes, uploadedAt: new Date(saved.uploaded_at) } }
}
