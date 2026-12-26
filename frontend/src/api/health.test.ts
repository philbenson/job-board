import { afterEach, describe, expect, it, vi } from 'vitest'
import { fetchHealth, type HealthBody } from './health.ts'

const OK = { status: 'ok', database: 'ok' } satisfies HealthBody
const UNAVAILABLE = {
  status: 'unavailable',
  database: 'unreachable',
} satisfies HealthBody

// A body the contract allows, typed so it changes when the backend's does.
function answer(status: number, body: HealthBody): Response {
  return answerText(status, JSON.stringify(body))
}

// A body outside the contract, written out on purpose.
function answerText(status: number, text: string): Response {
  return new Response(text, {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

describe('fetchHealth', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('reports ok for a 200 whose status is ok', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => answer(200, OK)),
    )

    await expect(fetchHealth()).resolves.toBe('ok')
  })

  it.each([
    ['a 503 from the service', () => answer(503, UNAVAILABLE)],
    ['a status of ok on an error code', () => answer(500, OK)],
    ['a success code other than 200', () => answer(203, OK)],
    ['a body that does not parse', () => answerText(200, 'Service is fine')],
  ])('has no answer for %s', async (_case, reply) => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => reply()),
    )

    await expect(fetchHealth()).resolves.toBe('not-sent')
  })

  it.each([
    [
      'a 200 with a status outside the contract',
      () => answerText(200, '{"status": "degraded"}'),
    ],
    ['a body that is not an object', () => answerText(200, 'null')],
  ])('says that the page is too old for %s', async (_case, reply) => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => reply()),
    )

    await expect(fetchHealth()).resolves.toBe('page-too-old')
  })

  it('asks the service through the /api prefix', async () => {
    const fetchMock = vi.fn(async (_url: string) => answer(200, OK))
    vi.stubGlobal('fetch', fetchMock)

    await fetchHealth()

    expect(fetchMock).toHaveBeenCalledWith('/api/health', expect.anything())
  })
})
