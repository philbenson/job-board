import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import * as profile from './profileLimits.ts'
import * as service from './serviceLimits.ts'

// Read as the test runs, never imported: the container image type-checks this folder
// without the backend's beside it.
const path = `${import.meta.dirname}/../../../backend/openapi.json`
const description: unknown = JSON.parse(readFileSync(path, 'utf8'))

// How the description names each: `maximum` of a number, and the service's own two of
// a text and a list, which it counts once the text is trimmed and the repeats are
// gone. A list's `maxItems` is another number, the most that may be sent.
const LONGEST = 'x-longest-taken'
const MOST = 'x-most-taken'

const UPLOAD = ['paths', '/resume', 'put', 'requestBody']
const FILE = [...UPLOAD, 'content', 'application/pdf', 'schema']

/** Where a field of a body is described: `items` after it for each of a list. */
const at = (schema: string, field: string, ...rest: string[]) => [
  'components',
  'schemas',
  schema,
  'properties',
  field,
  ...rest,
]

/** Every place where the description gives the number. */
const PLACES: Record<keyof typeof service | keyof typeof profile, string[][]> = {
  MAX_SEARCH_LENGTH: [at('LeadSearch', 'place', LONGEST), at('LeadSearch', 'company', LONGEST)],
  MAX_REASON_LENGTH: [at('Passed', 'reason', LONGEST)],
  MAX_NOTE_LENGTH: [at('UpdateToWrite', 'note', LONGEST)],
  MAX_JOB_NOTE_LENGTH: [at('JobNote', 'note', LONGEST)],
  MAX_NOTE_LINE_LENGTH: [
    at('JobNote', 'still_weighing', LONGEST),
    at('JobNote', 'technologies', LONGEST),
  ],
  MAX_FURTHER_LINKS: [at('JobNote', 'further_links', MOST)],
  MAX_COUNT: [
    at('WorkplaceRating', 'given_by', 'maximum'),
    at('ApplicationForm', 'written_answers', 'maximum'),
    at('ApplicationForm', 'long_answers', 'maximum'),
  ],
  HIGHEST_WORKPLACE_RATING: [at('WorkplaceRating', 'score', 'maximum')],
  MAX_JOB_DETAIL_LENGTH: [
    ...['JobToAdd', 'Correction'].flatMap((body) =>
      ['title', 'company', 'location', 'pay_summary'].map((field) => at(body, field, LONGEST)),
    ),
    at('JobNote', 'agency', LONGEST),
    at('WorkplaceRating', 'whose', LONGEST),
    at('FurtherLink', 'name', LONGEST),
    at('DocumentToWrite', 'title', LONGEST),
  ],
  MAX_DOCUMENT_ABOUT_LENGTH: [at('DocumentToWrite', 'about', LONGEST)],
  MAX_DOCUMENT_LENGTH: [at('DocumentToWrite', 'text', LONGEST)],
  MAX_JOB_TEXT_LENGTH: [
    at('JobToAdd', 'description', LONGEST),
    at('Correction', 'description', LONGEST),
  ],
  MAX_ANSWER_LENGTH: [at('AnswerToSend', 'text', LONGEST)],
  MAX_QUESTION_LENGTH: [at('QuestionToAsk', 'question', LONGEST)],
  MAX_RESUME_TEXT_LENGTH: [at('CheckedText', 'text', LONGEST), at('TheirText', 'text', LONGEST)],
  LONGEST_ADDRESS: [
    at('LinkToAdd', 'address', 'maxLength'),
    at('WorkplaceRating', 'url', LONGEST),
    at('FurtherLink', 'url', LONGEST),
  ],
  MAX_FILTER_WORDS: [at('FilterWords', 'words', MOST)],
  MAX_DROPPED: [['paths', '/filters/dropped', 'get', 'x-most-listed']],
  MAX_RESUME_BYTES: [[...FILE, 'maxLength']],
  MAX_RESUME_PAGES: [[...UPLOAD, 'x-most-pages-read']],
  LONGEST_ARRIVAL_SECONDS: [[...UPLOAD, 'x-longest-arrival-seconds']],
  MAX_WEIGHT: ['fit', 'newness', 'pay', 'place'].map((part) => at('LeadWeights', part, 'maximum')),
  LOWEST_SCORE: [at('Lead', 'score', 'minimum'), at('JobNote', 'own_fit', 'minimum')],
  HIGHEST_SCORE: [at('Lead', 'score', 'maximum'), at('JobNote', 'own_fit', 'maximum')],
  HIGHEST_FIT: [at('Lead', 'fit', 'maximum')],
  HIGHEST_RANK: [at('Lead', 'rank', 'maximum')],

  MAX_TARGET_TITLES: [at('TargetTitles', 'titles', MOST)],
  MAX_TITLE_LENGTH: [
    at('TargetTitles', 'titles', 'items', LONGEST),
    at('TitleRange', 'nearby_titles', 'items', LONGEST),
    at('Application', 'title', LONGEST),
    at('FilterWords', 'words', 'items', LONGEST),
  ],
  MAX_NEARBY_TITLES: [at('TitleRange', 'nearby_titles', MOST)],
  MAX_OFFICES: [at('Places', 'offices', MOST)],
  MAX_CITY_LENGTH: [at('Office', 'city', LONGEST)],
  DAYS_ON_SITE: [at('Office', 'days_a_week', 'maximum'), at('JobNote', 'office_days', 'maximum')],
  MAX_RELOCATE_FOR: [at('Places', 'relocate_for', MOST)],
  MAX_COMPANY_LENGTH: [
    at('Places', 'relocate_for', 'items', LONGEST),
    at('Companies', 'watch', 'items', LONGEST),
    at('Application', 'company', LONGEST),
  ],
  MAX_PAY_USD: [
    at('Pay', 'floor_usd', 'maximum'),
    at('Pay', 'ask_usd', 'maximum'),
    ...['pay_to_ask', 'pay_asked', 'posted_pay_low', 'posted_pay_high'].map((pay) =>
      at('JobNote', pay, 'maximum'),
    ),
  ],
  MAX_SKILLS: [at('Skills', 'skills', MOST)],
  MAX_SKILL_LENGTH: [at('Skill', 'name', LONGEST)],
  MAX_YEARS: [at('Skill', 'years', 'maximum')],
  MAX_GAPS: [at('Gaps', 'apply_with', MOST), at('Gaps', 'trade_offs', MOST)],
  MAX_GAP_LENGTH: [
    at('Gaps', 'apply_with', 'items', LONGEST),
    at('Gaps', 'trade_offs', 'items', LONGEST),
  ],
  MAX_INDUSTRIES: [at('DealBreakers', 'industries', MOST)],
  MAX_INDUSTRY_LENGTH: [at('DealBreakers', 'industries', 'items', LONGEST)],
  MAX_WATCHED: [at('Companies', 'watch', MOST)],
  MAX_APPLIED: [at('Companies', 'applied', MOST)],
  MAX_RULES: [at('OwnRules', 'rules', MOST)],
  MAX_RULE_LENGTH: [at('OwnRules', 'rules', 'items', LONGEST)],
}

/** A field that may be null is described in the first of two. */
function found(place: string[]): unknown {
  return place.reduce<unknown>((here, name) => {
    const { anyOf, ...own } = here as Record<string, unknown> & { anyOf?: unknown[] }
    return { ...(anyOf?.[0] as object | undefined), ...own }[name]
  }, description)
}

describe("the page's copies of the service's limits", () => {
  it.each(
    Object.entries({ ...service, ...profile }).flatMap(([name, copy]) =>
      PLACES[name as keyof typeof PLACES].map((place) => [name, place.join(' '), copy, place] as const),
    ),
  )('hold %s to the number at %s', (_name, _path, copy, place) => {
    expect(found(place)).toBe(copy)
  })
})
