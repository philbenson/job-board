import { type Check, fieldsOf, isDate, passes, wholeFrom } from './checks.ts'
import { refusalIn } from './refusals.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
import type { paths } from './schema.ts'
import { LONGEST_ARRIVAL_SECONDS } from './serviceLimits.ts'

type ReadOperation = paths['/resume']['get']
type UploadOperation = paths['/resume']['put']

export type ResumeBody =
  ReadOperation['responses'][200]['content']['application/json']

export type UploadedBody =
  UploadOperation['responses'][200]['content']['application/json']

export type UploadRefusalBody =
  UploadOperation['responses'][409 | 503]['content']['application/json']

export type Resume = { sizeBytes: number; uploadedAt: Date }

export type Loaded = { resume: Resume | null }

/** The service is taking or reading other resumes and has no place for this one yet. */
export type Busy = 'busy'

/** The file did not arrive in the time the service gives it, so it was not kept. */
export type TooSlow = 'too slow'

export type ResumeUpload = { resume: Resume } | Refused | Busy | TooSlow

export const LONGEST_ARRIVAL_MS = LONGEST_ARRIVAL_SECONDS * 1000
// The file has LONGEST_ARRIVAL_MS to arrive, which 5 MB does on a line of about 600
// kilobits a second. Then the service waits up to 15 seconds for a turn to read the
// text, since it reads one file at a time, and reads it for up to 15 more
// (TURN_WAIT_SECONDS and wall_seconds in the backend's resumes/text_reading.py). A few
// are left for the rest of the request.
const UPLOAD_LIMIT_MS = LONGEST_ARRIVAL_MS + 36_000

type ReadingBusyBody = UploadOperation['responses'][503]['content']['application/json']

// An upload's 503 that says anything else is not the service's own.
const READING_BUSY_DETAIL: ReadingBusyBody['detail'] = 'Resume reading is busy; try again in a minute'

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
 * The file is the request's body as it is, so the browser declares its length, which
 * the service needs. Refused when the person's data was deleted meanwhile. The
 * service's other refusals of the file read as "unknown": the panel checks the size and
 * the first bytes before it sends. "too slow" may read so too, since that answer may
 * not reach a browser still sending.
 */
export function uploadResume(
  getToken: GetToken,
  // The description types this body as a string, which is how OpenAPI spells a file.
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

/** "removed" also when there was none. */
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
