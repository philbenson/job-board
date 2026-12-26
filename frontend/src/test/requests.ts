import { vi } from 'vitest'

/** How a stand-in for the service answers one request, made anew each time, since a body is read once. */
export type Reply = (init?: RequestInit) => Promise<Response>

/** A request that never answers, not even when it is aborted. */
export const never = () => new Promise<never>(() => {})

/** A request that never answers, and fails the way fetch does when aborted. */
export function answerOnlyAbort(init?: RequestInit): Promise<Response> {
  return new Promise<Response>((_resolve, reject) => {
    init?.signal?.addEventListener('abort', () => {
      reject(new DOMException('The request was aborted', 'AbortError'))
    })
  })
}

/** Puts `answer` in the place of fetch, and gives what records each request. */
export function stubFetch(answer: (url: string, init?: RequestInit) => Promise<Response>) {
  const fetchMock = vi.fn(answer)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

/** Holds what `start` resolves to, once it has: undefined until then. */
export function watched<T>(start: () => Promise<T>): { result: T | undefined } {
  const seen: { result: T | undefined } = { result: undefined }
  void start().then((result) => {
    seen.result = result
  })
  return seen
}
