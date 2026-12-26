import { afterEach, describe, expect, it, vi } from 'vitest'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import {
  type ModelKeyRefusedBody,
  type NoModelKeyBody,
  readModelKey,
  type RemovalRefusedBody,
  removeModelKey,
  type SavedModelKeyBody,
  saveModelKey,
} from './modelKey.ts'

const KEY = 'sk-ant-api03-placeholder-abcd'

const SAVED = {
  provider: 'anthropic',
  last_four: 'abcd',
  checked_at: '2026-11-07T12:00:00Z',
  usable: true,
  failure: null,
  failed_at: null,
  scoring_stopped: null,
  scoring_stopped_at: null,
} satisfies SavedModelKeyBody
const NONE = { detail: 'no model key saved' } satisfies NoModelKeyBody
const REJECTED = {
  detail:
    'Anthropic did not accept that key. Is Anthropic the company that made it? If not, choose the company that did, and save the key again.',
  reason: 'rejected',
} satisfies ModelKeyRefusedBody
const UNREACHABLE = {
  detail:
    "Anthropic did not confirm the key, so nothing was saved. Try again later; if it keeps happening, check the key's limits in the Claude Console.",
  reason: 'unavailable',
} satisfies ModelKeyRefusedBody

const TOO_MANY_CHECKS = {
  detail: 'You have checked a key 10 times in the last hour, the most allowed. You can check the next in 50 minutes.',
  reason: 'too-many-checks',
} satisfies ModelKeyRefusedBody
const DATA_DELETED = {
  detail: 'Your data was deleted while this was on its way, so nothing was saved.',
} satisfies ModelKeyRefusedBody

// A body the contract allows, typed so it changes when the backend's does.
function answer(
  status: number,
  body: SavedModelKeyBody | NoModelKeyBody | ModelKeyRefusedBody,
): Response {
  return answerText(status, JSON.stringify(body))
}

// A body outside the contract, written out on purpose.
function answerText(status: number, text: string): Response {
  return new Response(text, {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function serviceAnswers(response: () => Response) {
  const fetchMock = vi.fn(
    async (_url: string, _init?: RequestInit) => response(),
  )
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

const signal = () => new AbortController().signal

describe('readModelKey', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('reads the saved key with the session token', async () => {
    const fetchMock = serviceAnswers(() => answer(200, SAVED))

    await expect(readModelKey(signedIn, signal())).resolves.toEqual({
      saved: SAVED,
    })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/model-key')
    expect(init?.method ?? 'GET').toBe('GET')
    expect(new Headers(init?.headers).get('Authorization')).toBe(
      `Bearer ${TOKEN}`,
    )
  })

  it.each(['openai', 'google'] as const)('reads a saved key of %s', async (provider) => {
    const saved = { ...SAVED, provider }
    serviceAnswers(() => answer(200, saved))
    await expect(readModelKey(signedIn, signal())).resolves.toEqual({ saved })
  })

  it.each(['rejected', 'not-permitted', 'no-credit'] as const)(
    'reads a key scoring found %s',
    async (failure) => {
      const failed = { ...SAVED, failure, failed_at: '2026-11-09T12:00:00Z' }
      serviceAnswers(() => answer(200, failed))
      await expect(readModelKey(signedIn, signal())).resolves.toEqual({
        saved: failed,
      })
    },
  )

  it('reports none for a 404', async () => {
    serviceAnswers(() => answer(404, NONE))
    await expect(readModelKey(signedIn, signal())).resolves.toBe('none')
  })

  it.each([
    ['a 500', () => answerText(500, '{"detail": "down"}')],
    ['a body that is not JSON', () => answerText(200, 'not json')],
  ])('has no answer for %s', async (_case, response) => {
    serviceAnswers(response)
    await expect(readModelKey(signedIn, signal())).resolves.toBe('not-sent')
  })

  it.each([
    [
      'a 200 of a provider the page does not know',
      () => answerText(200, JSON.stringify({ ...SAVED, provider: 'other' })),
    ],
    ['a 200 without the last four', () => answerText(200, '{"provider": "anthropic"}')],
    [
      'a 200 without whether the key is usable',
      () =>
        answerText(
          200,
          '{"provider": "anthropic", "last_four": "abcd", "checked_at": "2026-11-07T12:00:00Z"}',
        ),
    ],
    [
      'a 200 whose check time is not a time',
      () => answer(200, { ...SAVED, checked_at: 'yesterday' }),
    ],
    [
      'a 200 without the failure',
      () =>
        answerText(
          200,
          '{"provider": "anthropic", "last_four": "abcd", "checked_at": "2026-11-07T12:00:00Z", "usable": true}',
        ),
    ],
    [
      'a 200 with a failure of no known kind',
      () => answerText(200, JSON.stringify({ ...SAVED, failure: 'expired' })),
    ],
    [
      'a 200 with a stop of scoring of no known kind',
      () => answerText(200, JSON.stringify({ ...SAVED, scoring_stopped: 'server-error' })),
    ],
    [
      'a 200 whose stop of scoring has a time that is not one',
      () =>
        answer(200, { ...SAVED, scoring_stopped: 'spend-limit', scoring_stopped_at: 'yesterday' }),
    ],
    [
      'a 200 whose failure time is not a time',
      () =>
        answer(200, { ...SAVED, failure: 'rejected', failed_at: 'yesterday' }),
    ],
  ])('says that the page is too old for %s', async (_case, response) => {
    serviceAnswers(response)
    await expect(readModelKey(signedIn, signal())).resolves.toBe('page-too-old')
  })
})

describe('saveModelKey', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('puts the key with the session token and answers the saved key', async () => {
    const fetchMock = serviceAnswers(() => answer(200, SAVED))

    await expect(saveModelKey(signedIn, 'openai', KEY, signal())).resolves.toEqual({
      saved: SAVED,
    })
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/model-key')
    expect(init?.method).toBe('PUT')
    const headers = new Headers(init?.headers)
    expect(headers.get('Authorization')).toBe(`Bearer ${TOKEN}`)
    expect(headers.get('Content-Type')).toBe('application/json')
    expect(JSON.parse(String(init?.body))).toEqual({
      provider: 'openai',
      key: KEY,
    })
  })

  it.each([
    ['a 422', 422, REJECTED],
    ['a 503', 503, UNREACHABLE],
    ['a 429', 429, TOO_MANY_CHECKS],
    ['a 409', 409, DATA_DELETED],
  ])('passes on the sentence of %s refusal', async (_case, status, body) => {
    serviceAnswers(() => answer(status, body))
    await expect(saveModelKey(signedIn, 'openai', KEY, signal())).resolves.toEqual({
      refused: body.detail,
    })
  })

  it.each([
    [
      'a 422 listing problems with the body',
      () =>
        answerText(
          422,
          '{"detail": [{"type": "missing", "loc": ["body", "provider"], "msg": "Field required"}]}',
        ),
    ],
    ['a 500', () => answerText(500, '{"detail": "down"}')],
    ['a 200 outside the contract', () => answerText(200, '{}')],
    ['a body that is not JSON', () => answerText(503, 'Service Unavailable')],
  ])('has no answer for %s', async (_case, response) => {
    serviceAnswers(response)
    await expect(saveModelKey(signedIn, 'openai', KEY, signal())).resolves.toBe(
      'unknown',
    )
  })
})

describe('removeModelKey', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  const SHOWN = { checked_at: '2026-11-07T12:00:00.123456+01:00' }

  it('deletes the key it is told of, named by when it was checked, with the session token', async () => {
    const fetchMock = serviceAnswers(() => new Response(null, { status: 204 }))

    await expect(removeModelKey(signedIn, SHOWN, signal())).resolves.toBe('removed')
    const [url, init] = fetchMock.mock.calls[0]
    expect(url).toBe('/api/model-key?checked_at=2026-11-07T12%3A00%3A00.123456%2B01%3A00')
    expect(init?.method).toBe('DELETE')
    expect(new Headers(init?.headers).get('Authorization')).toBe(
      `Bearer ${TOKEN}`,
    )
  })

  it('hears why a key is not removed', async () => {
    const body: RemovalRefusedBody = { detail: 'A check is running.' }
    serviceAnswers(() => answer(409, body))
    await expect(removeModelKey(signedIn, SHOWN, signal())).resolves.toEqual({
      refused: 'A check is running.',
    })
  })

  it('has no answer for any other answer', async () => {
    serviceAnswers(() => answerText(500, '{"detail": "down"}'))
    await expect(removeModelKey(signedIn, SHOWN, signal())).resolves.toBe('unknown')
  })
})
