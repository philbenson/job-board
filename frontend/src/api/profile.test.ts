import { afterEach, describe, expect, it, vi } from 'vitest'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import {
  fetchProfile,
  fetchSection,
  holdsSent,
  saveSection,
  type ProfileBody,
  type SaveRefusalBody,
  type SectionBody,
  type SectionRoute,
  type StoredSection,
} from './profile.ts'
import { fullProfile, profileWith } from '../test/profileAnswers.ts'

const FULL = fullProfile()
const TOO_LONG = {
  detail: [
    {
      loc: ['body', 'titles', 0],
      msg: 'A target title can be at most 100 characters',
      type: 'target_title_too_long',
      input: 'x'.repeat(101),
    },
  ],
} satisfies SaveRefusalBody

// A body the contract allows, typed so it changes when the backend's does.
function answer(status: number, body: ProfileBody | SaveRefusalBody): Response {
  return answerText(status, JSON.stringify(body))
}

// A body outside the contract, written out on purpose.
function answerText(status: number, text: string): Response {
  return new Response(text, {
    status,
    headers: { 'Content-Type': 'application/json' },
  })
}

function stubFetch(reply: (url: string, init?: RequestInit) => Promise<Response>) {
  const fetchMock = vi.fn(reply)
  vi.stubGlobal('fetch', fetchMock)
  return fetchMock
}

// The full profile as JSON, with one place in it changed by `change`, which
// may break the contract on purpose.
function fullWith(change: (profile: Record<string, any>) => void): string {
  const profile = structuredClone(FULL) as Record<string, any>
  change(profile)
  return JSON.stringify(profile)
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('fetchProfile', () => {
  it('reads every section from a 200, sending the token as a bearer token', async () => {
    let init: RequestInit | undefined
    const fetchMock = stubFetch(async (_url, given) => {
      init = given
      return answer(200, FULL)
    })

    await expect(fetchProfile(signedIn)).resolves.toEqual({
      profile: FULL,
    })
    expect(fetchMock).toHaveBeenCalledWith('/api/profile', expect.anything())
    expect(new Headers(init?.headers).get('Authorization')).toBe(
      `Bearer ${TOKEN}`,
    )
  })

  it('reads a profile whose every section but the titles is unanswered', async () => {
    stubFetch(async () => answer(200, profileWith([])))

    await expect(fetchProfile(signedIn)).resolves.toEqual({
      profile: profileWith([]),
    })
  })

  it.each([
    ['a target title that is not text', (p: Record<string, any>) => (p.target_titles = ['a', 7])],
    ['target titles that are null', (p: Record<string, any>) => (p.target_titles = null)],
    ['a yes-or-no in the title range given as text', (p: Record<string, any>) => (p.title_range.lower_level_ok = 'true')],
    ['days in the office that are not whole', (p: Record<string, any>) => (p.places.offices[0].days_a_week = 2.5)],
    ['an office with a key it does not name', (p: Record<string, any>) => (p.places.offices[0].country = 'US')],
    ['a state that is not a code', (p: Record<string, any>) => (p.places.states = ['ZZ'])],
    ['a state code inherited by every object', (p: Record<string, any>) => (p.places.states = ['constructor'])],
    ['pay given as text', (p: Record<string, any>) => (p.pay.floor_usd = '90000')],
    ['a skill without its years', (p: Record<string, any>) => delete p.skills.skills[0].years],
    ['trade-offs that are not a list', (p: Record<string, any>) => (p.gaps.trade_offs = 'A longer commute')],
    ['a company size the backend does not offer', (p: Record<string, any>) => (p.deal_breakers.company_sizes = ['1-9'])],
    ['a job applied to with a key it does not name', (p: Record<string, any>) => (p.companies.applied[0].salary = 1)],
    ['own rules with a key they do not name', (p: Record<string, any>) => (p.own_rules.notes = [])],
    ['a section that is missing', (p: Record<string, any>) => delete p.own_rules],
    ['a section that is a list', (p: Record<string, any>) => (p.pay = [1, 2])],
  ])('says that the page is too old for %s', async (_case, change) => {
    stubFetch(async () => answerText(200, fullWith(change)))

    await expect(fetchProfile(signedIn)).resolves.toBe('page-too-old')
  })

  it.each([
    ['a 503', () => answerText(503, '{"detail": "down"}')],
    ['a success code other than 200', () => answer(203, FULL)],
    ['a body that does not parse', () => answerText(200, 'Designer')],
  ])('has no answer for %s', async (_case, reply) => {
    stubFetch(async () => reply())

    await expect(fetchProfile(signedIn)).resolves.toBe('not-sent')
  })

  it.each([
    ['a 200 that is empty', () => answerText(200, '{}')],
    ['a body that is not an object', () => answerText(200, 'null')],
  ])('says that the page is too old for %s', async (_case, reply) => {
    stubFetch(async () => reply())

    await expect(fetchProfile(signedIn)).resolves.toBe('page-too-old')
  })
})

// One save: the route, its body, and the section the backend then holds.
function save<Route extends SectionRoute>(
  route: Route,
  body: SectionBody<Route>,
  stored: StoredSection<Route>,
) {
  return { route, body, stored, send: () => saveSection(signedIn, route, body) }
}

const SAVES = [
  save('/profile/target-titles', { titles: FULL.target_titles }, FULL.target_titles),
  save('/profile/title-range', FULL.title_range, FULL.title_range),
  save('/profile/places', FULL.places, FULL.places),
  save('/profile/pay', FULL.pay, FULL.pay),
  save('/profile/skills', FULL.skills, FULL.skills),
  save('/profile/gaps', FULL.gaps, FULL.gaps),
  save('/profile/deal-breakers', FULL.deal_breakers, FULL.deal_breakers),
  save('/profile/companies', FULL.companies, FULL.companies),
  save('/profile/own-rules', FULL.own_rules, FULL.own_rules),
]

describe('saveSection', () => {
  it.each(SAVES.map((one) => [one.route, one] as const))(
    'puts the body for %s as JSON with the bearer token and reads back the stored section',
    async (route, one) => {
      let init: RequestInit | undefined
      const fetchMock = stubFetch(async (_url, given) => {
        init = given
        return answer(200, FULL)
      })

      await expect(one.send()).resolves.toEqual({
        section: one.stored,
      })
      expect(fetchMock).toHaveBeenCalledWith(`/api${route}`, expect.anything())
      expect(init?.method).toBe('PUT')
      const headers = new Headers(init?.headers)
      expect(headers.get('Authorization')).toBe(`Bearer ${TOKEN}`)
      expect(headers.get('Content-Type')).toBe('application/json')
      expect(JSON.parse(init?.body as string)).toEqual(one.body)
    },
  )

  it('reads back the section as the backend stored it, not as it was sent', async () => {
    stubFetch(async () => answer(200, profileWith(['Designer'])))

    await expect(
      saveSection(signedIn, '/profile/target-titles', { titles: ['Designer', ' designer '] }),
    ).resolves.toEqual({ section: ['Designer'] })
  })

  // A deploy can add a field while a page is open: the save is stored all
  // the same, and only the saved section's shape says what was stored.
  it.each([
    ['a section the page does not know', (p: Record<string, any>) => (p.scoring = { weights: [] })],
    ['a key another section does not name', (p: Record<string, any>) => (p.pay.bonus_usd = 1)],
    ['another section in a shape the page does not know', (p: Record<string, any>) => (p.skills = 'many')],
  ])('reads back the saved section from an answer with %s', async (_case, change) => {
    stubFetch(async () => answerText(200, fullWith(change)))

    await expect(saveSection(signedIn, '/profile/places', FULL.places)).resolves.toEqual({
      section: FULL.places,
    })
  })

  it.each([
    ['a key the saved section does not name', (p: Record<string, any>) => (p.places.country = 'US')],
    ['a key an office does not name', (p: Record<string, any>) => (p.places.offices[0].country = 'US')],
    ['the saved section in another shape', (p: Record<string, any>) => (p.places.remote_ok = 'yes')],
  ])('has no answer for an answer with %s', async (_case, change) => {
    stubFetch(async () => answerText(200, fullWith(change)))

    await expect(saveSection(signedIn, '/profile/places', FULL.places)).resolves.toBe('unknown')
  })

  it('has no answer when the reply still holds the saved section as unanswered', async () => {
    stubFetch(async () => answer(200, profileWith(['Designer'])))

    await expect(
      saveSection(signedIn, '/profile/pay', { floor_usd: 1, ask_usd: 2 }),
    ).resolves.toBe('unknown')
  })

  it("reports the backend's rule for a 422 and where in the body it points", async () => {
    stubFetch(async () => answer(422, TOO_LONG))

    await expect(
      saveSection(signedIn, '/profile/target-titles', { titles: ['x'.repeat(101)] }),
    ).resolves.toEqual({
      refused: 'A target title can be at most 100 characters',
      at: ['titles', 0],
    })
  })

  it('reports a place inside one item of a list, as the backend names it', async () => {
    // As the backend answers an office whose city is too long.
    const refusal = {
      detail: [
        {
          loc: ['body', 'offices', 1, 'city'],
          msg: 'A city can be at most 100 characters',
          type: 'city_too_long',
        },
      ],
    } satisfies SaveRefusalBody
    stubFetch(async () => answer(422, refusal))

    await expect(saveSection(signedIn, '/profile/places', FULL.places)).resolves.toEqual({
      refused: 'A city can be at most 100 characters',
      at: ['offices', 1, 'city'],
    })
  })

  it.each([
    ['the whole body', ['body'], []],
    ['a place outside the body', ['query', 'titles'], []],
    ['a place with a part that is neither text nor a number', ['body', 'titles', null], []],
    ['a place that is not a list', 'body', []],
  ])('points nowhere for a 422 about %s', async (_case, loc, at) => {
    stubFetch(async () =>
      answerText(422, JSON.stringify({ detail: [{ loc, msg: 'Refused', type: 'refused' }] })),
    )

    await expect(
      saveSection(signedIn, '/profile/target-titles', { titles: ['Designer'] }),
    ).resolves.toEqual({ refused: 'Refused', at })
  })

  it.each([
    ['a 500', () => answerText(500, 'Internal Server Error')],
    ['a 200 without the titles', () => answerText(200, '{}')],
    ['a 200 that is not an object', () => answerText(200, 'null')],
    ['a 422 without a detail list', () => answerText(422, '{"detail": "no"}')],
    ['a 422 with an empty detail list', () => answerText(422, '{"detail": []}')],
    ['a 422 whose first entry has no message', () => answerText(422, '{"detail": [{"loc": []}]}')],
    ['a 422 that does not parse', () => answerText(422, 'Unprocessable')],
  ])('has no answer for %s', async (_case, reply) => {
    stubFetch(async () => reply())

    await expect(
      saveSection(signedIn, '/profile/target-titles', { titles: ['Designer'] }),
    ).resolves.toBe('unknown')
  })
})

describe('fetchSection', () => {
  it('reads the one section a route saves, null before its first save', async () => {
    stubFetch(async () => answer(200, { ...profileWith(['Designer']), pay: FULL.pay }))

    await expect(fetchSection(signedIn, '/profile/pay')).resolves.toEqual({ section: FULL.pay })
    await expect(fetchSection(signedIn, '/profile/places')).resolves.toEqual({ section: null })
  })

  it('has no section when the profile could not be read', async () => {
    stubFetch(async () => answerText(503, 'Service Unavailable'))

    await expect(fetchSection(signedIn, '/profile/pay')).resolves.toBe('not-sent')
  })
})

describe('holdsSent', () => {
  it('knows a section sent with its fields in another order', () => {
    const { remote_ok, offices, ...others } = FULL.places
    const turned = offices.map(({ city, days_a_week }) => ({ days_a_week, city }))

    expect(holdsSent<'/profile/places'>(FULL.places, { ...others, offices: turned, remote_ok })).toBe(
      true,
    )
  })

  it('knows target titles, which are read back without their name', () => {
    expect(holdsSent<'/profile/target-titles'>(['Designer'], { titles: ['Designer'] })).toBe(true)
  })

  it.each([
    ['nothing', null],
    ['them in other words', ['designer']],
    ['them in another order', ['Writer', 'Designer']],
  ])('is false of a section holding %s', (_case, section) => {
    const body = { titles: ['Designer', 'Writer'] }

    expect(holdsSent<'/profile/target-titles'>(section, body)).toBe(false)
  })
})
