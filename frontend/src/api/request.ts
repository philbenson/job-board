/**
 * How every client in this folder asks the service, and what may come back.
 *
 * A new client calls `request` with its route and a `read` that makes something
 * of the answers it knows, by status and body:
 *
 *     export function renameThing(getToken: GetToken, name: string, signal?: AbortSignal) {
 *       return request({
 *         getToken,
 *         path: '/thing',
 *         method: 'PUT',
 *         json: { name },
 *         signal,
 *         read: (status, body) =>
 *           status === 200 && isThing(body) ? { thing: body } : refusalIn(status, body),
 *       })
 *     }
 *
 * The panel handles "aborted" by doing nothing. For a change that is "unknown"
 * it reads once how things stand before it says anything, since the change may
 * have been made, and says "not yet" where the service can be at work for longer
 * than that. Whatever else `failed` finds, `whyNot` words, and what asks again by
 * itself stops at what `isFinal` finds.
 */

/** Clerk's session token, or null when nobody is signed in. */
export type GetToken = () => Promise<string | null>

/** The service did not do as it was asked, with the sentence to show for it. */
export type Refused = { refused: string }

/**
 * Why there is no answer to show:
 * - "signed-out": there is no session, or the service answered 401. Nothing was
 *   changed, and nothing will be until the person signs in again.
 * - "page-too-old": a read succeeded, with a body its client cannot read, as when
 *   it holds a value the service has begun to send since the page was loaded. Only
 *   loading the page again helps.
 * - "not-sent": nothing was changed. A change never left the page, or a read had
 *   no other answer that its client understands.
 * - "unknown": a change was sent, and had no answer that its client understands.
 *   It may have been made.
 */
export type NoAnswer = 'signed-out' | 'page-too-old' | 'not-sent' | 'unknown'

type Final = 'signed-out' | 'page-too-old'

/** What a request came to: "aborted" only when its caller gave it up. */
export type Outcome<Answer> = Answer | NoAnswer | 'aborted'

/** What to show when no press can work until the person signs in. */
export const SIGN_IN_AGAIN = 'The service did not accept your sign-in. Sign in again.'

/** What to show when the page cannot read what the service answers. */
export const RELOAD =
  'This page is older than the service and cannot read its answer. Copy anything you have not saved, then reload the page.'

// Most routes read or write a few of one person's rows, so a reply slower than
// this is no reply.
const USUAL_LIMIT_MS = 5_000

type Asked<Answer> = {
  /** Null for a route that anybody may ask. */
  getToken: GetToken | null
  /** The route with its query, without the `/api` before it. */
  path: string
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE'
  /** Set for a route that changes nothing though its method is not GET. */
  onlyReads?: boolean
  json?: unknown
  pdf?: Blob
  signal?: AbortSignal | undefined
  /** The longest wait, for the token and the answer together. */
  limitMs?: number | undefined
  /**
   * What an answer means, or null for one the client does not understand.
   * `body` is undefined when it is not JSON. It is never asked of a 401.
   */
  read: (status: number, body: unknown) => Answer | null
}

/**
 * Asks the service once. Settles at the limit or at the caller's abort even if
 * the token or the answer never comes, and cancels the request at either.
 * Never rejects.
 */
export function request<Answer>({
  getToken,
  path,
  method = 'GET',
  onlyReads = method === 'GET',
  json,
  pdf,
  signal,
  limitMs = USUAL_LIMIT_MS,
  read,
}: Asked<Answer>): Promise<Outcome<Answer>> {
  if (signal?.aborted) {
    return Promise.resolve('aborted')
  }
  // Its own controller, so the limit cancels the request without making the
  // caller's signal read as aborted.
  const cancel = new AbortController()
  let left = false
  const noAnswer = (): NoAnswer => (left && !onlyReads ? 'unknown' : 'not-sent')

  async function ask(): Promise<Answer | NoAnswer> {
    const headers: Record<string, string> = {}
    if (getToken !== null) {
      const token = await getToken()
      if (cancel.signal.aborted) {
        return noAnswer()
      }
      if (token === null) {
        return 'signed-out'
      }
      headers.Authorization = `Bearer ${token}`
    }
    if (json !== undefined) {
      headers['Content-Type'] = 'application/json'
    } else if (pdf !== undefined) {
      headers['Content-Type'] = 'application/pdf'
    }
    left = true
    const response = await fetch(`/api${path}`, {
      method,
      headers,
      body: pdf ?? (json === undefined ? undefined : JSON.stringify(json)),
      signal: cancel.signal,
    })
    if (response.status === 401) {
      return 'signed-out'
    }
    const answered = parsed(await response.text())
    const outcome = read(response.status, answered)
    if (outcome === null && onlyReads && response.status === 200 && answered !== undefined) {
      return 'page-too-old'
    }
    return outcome ?? noAnswer()
  }

  return new Promise((resolve) => {
    // The first outcome wins; a later one finds the promise settled.
    const finish = (outcome: Outcome<Answer>): void => {
      clearTimeout(timer)
      signal?.removeEventListener('abort', giveUp)
      resolve(signal?.aborted ? 'aborted' : outcome)
    }
    const giveUp = (): void => {
      cancel.abort()
      finish(noAnswer())
    }
    const timer = setTimeout(giveUp, limitMs)
    signal?.addEventListener('abort', giveUp)
    ask().then(finish, () => {
      finish(noAnswer())
    })
  })
}

function parsed(text: string): unknown {
  try {
    return JSON.parse(text)
  } catch {
    return undefined
  }
}

/** Whether there is nothing to show for a request but why, which `whyNot` says. */
export function failed<Came>(outcome: Came): outcome is Extract<Came, NoAnswer | Refused> {
  return (
    outcome === 'signed-out' ||
    outcome === 'page-too-old' ||
    outcome === 'not-sent' ||
    outcome === 'unknown' ||
    (typeof outcome === 'object' && outcome !== null && 'refused' in outcome)
  )
}

/**
 * Whether asking again would come to the same until the person signs in again
 * or reloads the page.
 */
export function isFinal<Came>(outcome: Came): outcome is Extract<Came, Final> {
  return outcome === 'signed-out' || outcome === 'page-too-old'
}

/**
 * The sentence for a request that failed: the service's own for a refusal, to
 * sign in again or to reload the page when that is the cure, and otherwise the
 * panel's own.
 */
export function whyNot(failure: NoAnswer | Refused, otherwise: string): string {
  if (typeof failure === 'object') {
    return failure.refused
  }
  if (failure === 'signed-out') {
    return SIGN_IN_AGAIN
  }
  return failure === 'page-too-old' ? RELOAD : otherwise
}
