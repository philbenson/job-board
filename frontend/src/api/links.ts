import { type Check, fieldsOf, isDate, isFit, isScore, isText, orNull } from './checks.ts'
import { forForm, refusedFor, type RefusedForm } from './refusals.ts'
import { type GetToken, type Outcome, request } from './request.ts'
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

// The answers to an add that carry a sentence for the person.
const REFUSAL_STATUSES = new Set([409, 422, 429])

type NoSuchLinkBody =
  paths['/links/{link_id}']['delete']['responses'][404]['content']['application/json']

// What the backend says of a link that is not there, and not of a route that is not.
// Its type is the backend's own sentence, so another wording fails the type check here.
const NO_SUCH_LINK: NoSuchLinkBody['detail'] = 'no such link'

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
 * The signed-in person's links.
 */
export function readLinks(
  getToken: GetToken,
  signal: AbortSignal,
): Promise<Outcome<{ links: Link[] }>> {
  return request({
    getToken,
    path: '/links',
    signal,
    read: (status, body) => {
      const links = status === 200 ? fieldsOf<LinksBody>(body)?.links : null
      return Array.isArray(links) && links.every(isLink) ? { links } : null
    },
  })
}

/**
 * Sends an address to be added; `added` is false when the person already had a
 * link to that job. A 422 for a body the backend could not read at all is a
 * list of problems, which says nothing to a person, and not a refusal.
 */
export function addLink(
  getToken: GetToken,
  address: string,
  signal: AbortSignal,
): Promise<Outcome<{ link: Link; added: boolean } | RefusedForm>> {
  return request<{ link: Link; added: boolean } | RefusedForm>({
    getToken,
    path: '/links',
    method: 'POST',
    json: { address } satisfies LinkToAddBody,
    signal,
    read: (status, body) => {
      if (status === 200 || status === 201) {
        return isLink(body) ? { link: body, added: status === 201 } : null
      }
      return forForm(status, REFUSAL_STATUSES.has(status) ? refusedFor(body) : null)
    },
  })
}

/**
 * Removes one of the person's links; "removed" also when it had already gone,
 * as after a removal in another tab.
 */
export function removeLink(
  getToken: GetToken,
  id: number,
  signal: AbortSignal,
): Promise<Outcome<'removed'>> {
  return request({
    getToken,
    path: `/links/${id}`,
    method: 'DELETE',
    signal,
    read: (status, body) => {
      const gone =
        status === 404 && fieldsOf<NoSuchLinkBody>(body)?.detail === NO_SUCH_LINK
      return status === 204 || gone ? 'removed' : null
    },
  })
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
