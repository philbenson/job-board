import { fieldsOf, isText, passes } from './checks.ts'
import { type RefusedAt, refusedAt } from './profile.ts'
import { type GetToken, type Outcome, request } from './request.ts'
import type { paths } from './schema.ts'

/** The person's list of words, as the backend's OpenAPI description defines it. */
export type FilterWordsBody =
  paths['/filters/words']['get']['responses'][200]['content']['application/json']

/** What a list would drop and let back, against the list saved now. */
export type FilterPreview =
  paths['/filters/words/preview']['post']['responses'][200]['content']['application/json']

/** The first of some filtered postings, and how many there are in all. */
export type FilteredPostings =
  paths['/filters/dropped']['get']['responses'][200]['content']['application/json']

/** One open posting, with what about its title drops it. */
export type FilteredPosting = FilteredPostings['postings'][number]

/** A check is already running: this person's, perhaps in another tab, or as many as run at once. */
export type Busy = 'busy'

type BusyBody =
  paths['/filters/words/preview']['post']['responses'][503]['content']['application/json']

// The backend's sentence for the preview's 503. Its type is that sentence, so
// another wording fails the type check here.
const CHECKING_BUSY_DETAIL: BusyBody['detail'] = 'A check is already running; try again in a moment'

// A preview waits up to 5 seconds for its turn (`PreviewTurns` in
// backend/src/job_board/title_filters/preview_turns.py), then puts every open title
// still to be rated to the person's search and judges those inside it twice. That is
// half a second at 10,000 of them, and under a second for a full profile, so it is given longer.
const PREVIEW_LIMIT_MS = 15_000

// Keyed by the backend's own kinds, so one it adds fails the type check here
// until the page can say what it means.
const KINDS: Record<FilteredPosting['kind'], true> = { word: true, level: true, language: true }

// One check per field, keyed by the body's own field names, so a field the
// backend adds or renames fails the type check here until it is checked.
const POSTING_FIELDS: Record<keyof FilteredPosting, (value: unknown) => boolean> = {
  posting_id: Number.isInteger,
  title: isText,
  company: isText,
  url: isText,
  source: isText,
  kind: (value) => typeof value === 'string' && Object.hasOwn(KINDS, value),
  word: isText,
}

/** Reads the signed-in person's words. */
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

/** Replaces the person's words with `words`, which come back as the backend stored them. */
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

/**
 * Asks what saving `words` would change, saving nothing: refused as a save is,
 * and "busy" when the service has no turn for it.
 */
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

/** Reads the open postings the last scoring run dropped for the person. */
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
