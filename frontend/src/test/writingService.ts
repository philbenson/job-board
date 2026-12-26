import { vi } from 'vitest'
import type { Standing } from '../api/writings.ts'

/** One answer of a route, made anew each time, since a body is read once. */
export type Reply = () => Promise<Response>

/** A request that never answers. */
export const never: Reply = () => new Promise<Response>(() => {})

/** The answer to one that was thrown away. */
export const thrownAway: Reply = () => Promise.resolve(new Response(null, { status: 204 }))

/**
 * How a kind of writing can stand for a job. The service names the last asked
 * for in every answer once there was one, so a test that says one is being
 * written, or was not, says which.
 */
export type Stands<Of extends Standing> = Partial<Of> &
  ({ running?: false; failure?: null } | { last_asked: number })

export type Others = (url: string, init?: RequestInit) => Promise<Response>

/**
 * Stands in for the routes of a job that `route` matches, whichever job it is.
 * Each request to one takes the next reply of its method, the last of them again
 * once there is no other, and one with none never answers. Any other request
 * goes to `others`, or fails.
 */
export function stubWritingRoutes(
  route: RegExp,
  given: Record<string, Reply[]>,
  others: Others = (url) => Promise.reject(new TypeError(`unexpected request to ${url}`)),
) {
  const replies = Object.fromEntries(
    Object.entries(given).map(([method, all]) => [method, [...all]]),
  )
  const asked: string[] = []
  const sent: unknown[] = []
  const tokens = new Set<string | null>()
  vi.stubGlobal('fetch', (url: string, init?: RequestInit) => {
    if (!route.test(url)) {
      return others(url, init)
    }
    const method = init?.method ?? 'GET'
    asked.push(`${method} ${url.replace('/api/leads/', '')}`)
    if (typeof init?.body === 'string') {
      sent.push(JSON.parse(init.body))
    }
    tokens.add(new Headers(init?.headers).get('Authorization'))
    const left = replies[method] ?? []
    return ((left.length > 1 ? left.shift() : left[0]) ?? never)()
  })
  return {
    /** The requests to these routes so far, as "GET 7/brief". */
    asked,
    /** The bodies of those that had one. */
    sent,
    tokens,
  }
}
