import { type Check, fieldsOf, isDate, isFit, isScore, isText, orNull } from './checks.ts'
import type { paths } from './schema.ts'

type LinksRoute = paths['/links']

/** The links route's body: the signed-in person's links, newest first. */
export type LinksBody = LinksRoute['get']['responses'][200]['content']['application/json']

/** One job the person added by its address, and how it stands. */
export type Link = LinksBody['links'][number]

/**
 * A link's job, when its board lists it or used to: what the board says of it,
 * its rating and its mark.
 */
export type LinkedPosting = NonNullable<Link['posting']>

/** What an add sends: the address as the person pasted it. */
export type LinkToAddBody = LinksRoute['post']['requestBody']['content']['application/json']

/** An add the backend refused, with a sentence to show the person. */
export type AddRefusedBody = LinksRoute['post']['responses'][422]['content']['application/json']

export type LinksRead = { links: Link[] } | 'unavailable'

/** `added` is false when the person already had a link to that job. */
export type LinkAdd = { link: Link; added: boolean } | { refused: string } | 'unavailable'

export type LinkRemoval = 'removed' | 'unavailable'

const LINKS_URL = '/api/links'
// The answers to an add that carry a sentence for the person.
const REFUSAL_STATUSES = new Set([409, 422, 429])
// What the backend says of a link that is not there, and not of a route that is not.
const NO_SUCH_LINK = 'no such link'

// Each keyed by the body's own names, so one the backend adds or renames fails
// the type check here until it is listed.
const SOURCES: Record<Link['source'], true> = { greenhouse: true, lever: true, ashby: true }
const SCORINGS: Record<LinkedPosting['scoring'], true> = {
  not_yet: true,
  scored: true,
  unreadable: true,
}
const MARKS: Record<NonNullable<LinkedPosting['marked']>, true> = { applied: true, passed: true }
// One check per field, so one the backend adds fails the type check here until
// it is checked.
const POSTING_FIELDS: Record<keyof LinkedPosting, Check> = {
  title: isText,
  company: isText,
  location: orNull(isText),
  url: isText,
  scoring: (value) => isOneOf(value, SCORINGS),
  score: orNull(isScore),
  reason: orNull(isText),
  fit: orNull(isFit),
  marked: orNull((value) => isOneOf(value, MARKS)),
}
// Whether a link in each state comes with its posting.
const HAS_POSTING: Record<Link['state'], boolean> = {
  waiting: false,
  open: true,
  closed: true,
  not_listed: false,
  not_reached: false,
}

/**
 * The signed-in person's links; "unavailable" for any answer but a 200 with a
 * body inside the contract, and for a failed request. Never rejects; the
 * caller sets the time limit.
 */
export async function readLinks(token: string, signal: AbortSignal): Promise<LinksRead> {
  try {
    const response = await fetch(LINKS_URL, {
      headers: { Authorization: `Bearer ${token}` },
      signal,
    })
    if (response.status !== 200) {
      return 'unavailable'
    }
    const links = fieldsOf<LinksBody>(await response.json())?.links
    return Array.isArray(links) && links.every(isLink) ? { links } : 'unavailable'
  } catch {
    return 'unavailable'
  }
}

/**
 * Sends an address to be added. The backend's 409, 422 and 429 refusals come
 * back with their sentence; any other answer, a body outside the contract, or
 * a failed request is "unavailable". Never rejects; the caller sets the time
 * limit.
 */
export async function addLink(
  token: string,
  address: string,
  signal: AbortSignal,
): Promise<LinkAdd> {
  const toAdd = { address } satisfies LinkToAddBody
  try {
    const response = await fetch(LINKS_URL, {
      method: 'POST',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
      },
      body: JSON.stringify(toAdd),
      signal,
    })
    const body: unknown = await response.json()
    if (response.status === 200 || response.status === 201) {
      return isLink(body) ? { link: body, added: response.status === 201 } : 'unavailable'
    }
    if (REFUSAL_STATUSES.has(response.status)) {
      // A 422 for a body the backend could not read at all is a list of
      // problems, not a refusal with a sentence, and reads as no answer.
      const detail = fieldsOf<AddRefusedBody>(body)?.detail
      return typeof detail === 'string' ? { refused: detail } : 'unavailable'
    }
    return 'unavailable'
  } catch {
    return 'unavailable'
  }
}

/**
 * Removes one of the person's links; "removed" also when it had already gone,
 * as after a removal in another tab. Never rejects; the caller sets the time
 * limit.
 */
export async function removeLink(
  token: string,
  id: number,
  signal: AbortSignal,
): Promise<LinkRemoval> {
  try {
    const response = await fetch(`${LINKS_URL}/${id}`, {
      method: 'DELETE',
      headers: { Authorization: `Bearer ${token}` },
      signal,
    })
    if (response.status === 204) {
      return 'removed'
    }
    if (response.status !== 404) {
      return 'unavailable'
    }
    const gone = fieldsOf<{ detail: string }>(await response.json())?.detail === NO_SUCH_LINK
    return gone ? 'removed' : 'unavailable'
  } catch {
    return 'unavailable'
  }
}

function isOneOf(value: unknown, known: object): boolean {
  return typeof value === 'string' && Object.hasOwn(known, value)
}

function isLink(body: unknown): body is Link {
  const fields = fieldsOf<Link>(body)
  return (
    fields !== null &&
    Number.isInteger(fields.id) &&
    isOneOf(fields.source, SOURCES) &&
    typeof fields.board === 'string' &&
    typeof fields.external_id === 'string' &&
    isDate(fields.pasted_at) &&
    isOneOf(fields.state, HAS_POSTING) &&
    (HAS_POSTING[fields.state as Link['state']]
      ? isLinkedPosting(fields.posting)
      : fields.posting === null)
  )
}

// A score and its reason come exactly with a job that is scored. Its fit may be
// null, as in a rating made before one was asked for; any other job's is.
function isLinkedPosting(body: unknown): body is LinkedPosting {
  const fields = fieldsOf<LinkedPosting>(body)
  if (
    fields === null ||
    !Object.entries(POSTING_FIELDS).every(([name, check]) =>
      check(fields[name as keyof LinkedPosting]),
    )
  ) {
    return false
  }
  return fields.scoring === 'scored'
    ? fields.score !== null && fields.reason !== null
    : fields.score === null && fields.reason === null && fields.fit === null
}
