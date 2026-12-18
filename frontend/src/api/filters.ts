import { askWithin } from './askWithin.ts'
import { refusedFrom, type Refused } from './profile.ts'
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

export type WordsLoaded = { kind: 'loaded'; words: string[] }
/** The list as the backend stored it, which may differ from what was sent. */
export type WordsSaved = { kind: 'saved'; words: string[] }
export type Previewed = { kind: 'previewed'; preview: FilterPreview }
export type DroppedLoaded = { kind: 'loaded'; dropped: FilteredPostings }

type NoAnswer = 'unavailable' | 'aborted'
export type WordsRead = WordsLoaded | NoAnswer
export type WordsSave = WordsSaved | Refused | NoAnswer
export type WordsPreview = Previewed | Refused | NoAnswer
export type DroppedRead = DroppedLoaded | NoAnswer

// The backend checks a token without a network call and reads or writes one
// person's rows, so a reply slower than this is treated as no reply at all.
export const FILTERS_TIMEOUT_MS = 5_000

// A preview judges every open title twice, about a second at 10,000 of them
// on an idle machine, so it is given longer.
export const PREVIEW_TIMEOUT_MS = 15_000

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
  kind: (value) => typeof value === 'string' && Object.hasOwn(KINDS, value),
  word: isText,
}

/**
 * Reads the signed-in person's words. Like every exchange here, it resolves
 * to an answer only for a 200 of the described shape; any other answer, a
 * failed request, or none within its limit resolves to "unavailable", and the
 * caller's abort to "aborted". None ever rejects.
 */
export function fetchFilterWords(token: string, signal?: AbortSignal): Promise<WordsRead> {
  return exchange(token, '/filters/words', {}, FILTERS_TIMEOUT_MS, signal, (body) =>
    isWords(body) ? { kind: 'loaded', words: body.words } : 'unavailable',
  )
}

/** Replaces the person's words with `words`; a 422 resolves to the rule it names. */
export function saveFilterWords(
  token: string,
  words: string[],
  signal?: AbortSignal,
): Promise<WordsSave> {
  return exchange(
    token,
    '/filters/words',
    sending('PUT', words),
    FILTERS_TIMEOUT_MS,
    signal,
    (body): WordsSaved | 'unavailable' =>
      isWords(body) ? { kind: 'saved', words: body.words } : 'unavailable',
    refusedFrom,
  )
}

/** Asks what saving `words` would change, saving nothing; a 422 resolves as a save's does. */
export function previewFilterWords(
  token: string,
  words: string[],
  signal?: AbortSignal,
): Promise<WordsPreview> {
  return exchange(
    token,
    '/filters/words/preview',
    sending('POST', words),
    PREVIEW_TIMEOUT_MS,
    signal,
    (body): Previewed | 'unavailable' =>
      isPreview(body) ? { kind: 'previewed', preview: body } : 'unavailable',
    refusedFrom,
  )
}

/** Reads the open postings the last scoring run dropped for the person. */
export function fetchDropped(token: string, signal?: AbortSignal): Promise<DroppedRead> {
  return exchange(token, '/filters/dropped', {}, FILTERS_TIMEOUT_MS, signal, (body) =>
    isPostings(body) ? { kind: 'loaded', dropped: body } : 'unavailable',
  )
}

function sending(method: string, words: string[]): RequestInit {
  return {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ words } satisfies FilterWordsBody),
  }
}

// `refused` reads a 422; a route that takes no body has none to read.
function exchange<Answer, Refusal = never>(
  token: string,
  route: Extract<keyof paths, `/filters/${string}`>,
  request: RequestInit,
  limitMs: number,
  signal: AbortSignal | undefined,
  read: (body: unknown) => Answer | 'unavailable',
  refused?: (body: unknown) => Refusal | 'unavailable',
): Promise<Answer | Refusal | NoAnswer> {
  return askWithin(
    limitMs,
    signal,
    async (requestSignal): Promise<Answer | Refusal | 'unavailable'> => {
      try {
        const response = await fetch(`/api${route}`, {
          ...request,
          headers: { ...request.headers, Authorization: `Bearer ${token}` },
          signal: requestSignal,
        })
        if (response.status === 422 && refused !== undefined) {
          return refused(await response.json())
        }
        return response.status === 200 ? read(await response.json()) : 'unavailable'
      } catch {
        return 'unavailable'
      }
    },
  )
}

// Every field may be missing or of any type until checked; naming the field
// through its body's type ties it to the backend's name for it.
function fieldsOf<Body>(value: unknown): Partial<Record<keyof Body, unknown>> {
  return typeof value === 'object' && value !== null ? value : {}
}

function isWords(value: unknown): value is FilterWordsBody {
  const { words } = fieldsOf<FilterWordsBody>(value)
  return Array.isArray(words) && words.every(isText)
}

function isPreview(value: unknown): value is FilterPreview {
  const { drops, lets_back } = fieldsOf<FilterPreview>(value)
  return isPostings(drops) && isPostings(lets_back)
}

function isPostings(value: unknown): value is FilteredPostings {
  const { postings, total } = fieldsOf<FilteredPostings>(value)
  return (
    Array.isArray(postings) &&
    postings.every(isPosting) &&
    Number.isInteger(total) &&
    (total as number) >= postings.length
  )
}

function isPosting(value: unknown): boolean {
  const fields = fieldsOf<FilteredPosting>(value)
  return Object.entries(POSTING_FIELDS).every(([name, check]) =>
    check(fields[name as keyof FilteredPosting]),
  )
}

function isText(value: unknown): value is string {
  return typeof value === 'string'
}
