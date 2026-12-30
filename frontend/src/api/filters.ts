import { fieldsOf, isText, passes } from './checks.ts'
import { type RefusedAt, refusedAt } from './profile.ts'
import { type GetToken, type Outcome, request } from './request.ts'
import type { paths } from './schema.ts'

export type FilterWordsBody =
  paths['/filters/words']['get']['responses'][200]['content']['application/json']

/** What a list would drop and let back, against the list saved now. */
export type FilterPreview =
  paths['/filters/words/preview']['post']['responses'][200]['content']['application/json']

/** The first of some filtered postings, and how many there are in all. */
export type FilteredPostings =
  paths['/filters/dropped']['get']['responses'][200]['content']['application/json']

export type FilteredPosting = FilteredPostings['postings'][number]

/**
 * A check is already running for this person, perhaps in another tab, or as many run as
 * the service runs at once.
 */
export type Busy = 'busy'

type BusyBody =
  paths['/filters/words/preview']['post']['responses'][503]['content']['application/json']

const CHECKING_BUSY_DETAIL: BusyBody['detail'] = 'A check is already running; try again in a moment'

// A preview waits up to 5 seconds for its turn (`PreviewTurns` in
// backend/src/job_board/title_filters/preview_turns.py), then goes through the open
// titles still to be rated, which takes under a second for 10,000 of them and a full
// profile.
const PREVIEW_LIMIT_MS = 15_000

const KINDS: Record<FilteredPosting['kind'], true> = { word: true, level: true, language: true }

const POSTING_FIELDS: Record<keyof FilteredPosting, (value: unknown) => boolean> = {
  posting_id: Number.isInteger,
  title: isText,
  company: isText,
  url: isText,
  source: isText,
  kind: (value) => typeof value === 'string' && Object.hasOwn(KINDS, value),
  word: isText,
}

export function fetchFilterWords(
  getToken: GetToken,
  signal?: AbortSignal,
): Promise<Outcome<FilterWordsBody>> {
  return request({
    getToken,
    path: '/filters/words',
    signal,
    read: (status, body) => (status === 200 ? wordsIn(body) : null),
  })
}

/** The words come back as the backend stored them. */
export function saveFilterWords(
  getToken: GetToken,
  words: string[],
  signal?: AbortSignal,
): Promise<Outcome<FilterWordsBody | RefusedAt>> {
  return request<FilterWordsBody | RefusedAt>({
    getToken,
    path: '/filters/words',
    method: 'PUT',
    json: { words } satisfies FilterWordsBody,
    signal,
    read: (status, body) => {
      if (status === 422) {
        return refusedAt(body)
      }
      return status === 200 ? wordsIn(body) : null
    },
  })
}

/** Asks what saving `words` would change, saving nothing. Refused as a save is. */
export function previewFilterWords(
  getToken: GetToken,
  words: string[],
  signal?: AbortSignal,
): Promise<Outcome<FilterPreview | RefusedAt | Busy>> {
  return request<FilterPreview | RefusedAt | Busy>({
    getToken,
    path: '/filters/words/preview',
    method: 'POST',
    onlyReads: true,
    json: { words } satisfies FilterWordsBody,
    signal,
    limitMs: PREVIEW_LIMIT_MS,
    read: (status, body) => {
      if (status === 422) {
        return refusedAt(body)
      }
      if (status === 503) {
        return fieldsOf<BusyBody>(body)?.detail === CHECKING_BUSY_DETAIL ? 'busy' : null
      }
      return status === 200 && isPreview(body) ? body : null
    },
  })
}

/** The open postings that the last scoring run dropped for the person. */
export function fetchDropped(
  getToken: GetToken,
  signal?: AbortSignal,
): Promise<Outcome<FilteredPostings>> {
  return request({
    getToken,
    path: '/filters/dropped',
    signal,
    read: (status, body) => (status === 200 && isPostings(body) ? body : null),
  })
}

function wordsIn(body: unknown): FilterWordsBody | null {
  const words = fieldsOf<FilterWordsBody>(body)?.words
  return Array.isArray(words) && words.every(isText) ? { words } : null
}

function isPreview(value: unknown): value is FilterPreview {
  const fields = fieldsOf<FilterPreview>(value)
  return isPostings(fields?.drops) && isPostings(fields?.lets_back)
}

function isPostings(value: unknown): value is FilteredPostings {
  const fields = fieldsOf<FilteredPostings>(value)
  const postings = fields?.postings
  const total = fields?.total
  return (
    Array.isArray(postings) &&
    postings.every(isPosting) &&
    Number.isInteger(total) &&
    (total as number) >= postings.length
  )
}

function isPosting(value: unknown): boolean {
  return passes(value, POSTING_FIELDS)
}
