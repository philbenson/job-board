import type { JobNote } from '../../api/jobNotes.ts'
import { DAYS_ON_SITE, MAX_PAY_USD } from '../../api/profileLimits.ts'
import {
  HIGHEST_WORKPLACE_RATING,
  LONGEST_ADDRESS,
  MAX_COUNT,
  MAX_FURTHER_LINKS,
  MAX_JOB_DETAIL_LENGTH,
  MAX_JOB_NOTE_LENGTH,
  MAX_NOTE_LINE_LENGTH,
} from '../../api/serviceLimits.ts'
import { asStored } from '../controls/storedText.ts'
import type { Problems } from '../controls/useFormFields.ts'
import { whyNothingHappens } from '../controls/whyNothingHappens.ts'
import { DAY_TO_COME, isToCome } from '../wording/dayText.ts'
import { grouped, lengthOf, wholeNumberFrom } from '../wording/textAndNumbers.ts'

// Each field of the form is named by its path in the note, which is how the service names
// the one that it refuses.
const LABELS = {
  note: 'Note',
  own_fit: 'How well the job fits you',
  still_weighing: 'Why you are still weighing it',
  pay_to_ask: 'Pay you mean to ask for, in US dollars a year',
  pay_asked: 'Pay you asked for, in US dollars a year',
  posted_pay_low: 'Lowest posted pay, in US dollars a year',
  posted_pay_high: 'Highest posted pay, in US dollars a year',
  office_days: 'Days a week in the office',
  must_move: 'Whether you would have to move',
  agency: 'Recruiting agency',
  technologies: 'Technologies',
  'workplace_rating.score': `Rating as a place to work, from 0 to ${HIGHEST_WORKPLACE_RATING}`,
  'workplace_rating.given_by': 'How many people gave that rating',
  'workplace_rating.whose': 'Site that gives that rating',
  'workplace_rating.url': 'Address of that rating',
  'application_form.questions': 'Questions on the application form',
  'application_form.written_answers': 'How many written answers it asks for',
  'application_form.long_answers': 'How many of those are long',
  'application_form.read_on': 'Day you read the application form',
} as const

type Asked = NonNullable<JobNote['application_form']>
type PlainField = keyof typeof LABELS
export type LinkField = `further_links.${number}.${'name' | 'url'}`
export type NoteField = PlainField | LinkField
export type TypedNote = Record<NoteField, string>

export const LINK_ROWS: readonly number[] = Array.from({ length: MAX_FURTHER_LINKS }, (_, row) => row)

export function linkFields(row: number): [name: LinkField, url: LinkField] {
  return [`further_links.${row}.name`, `further_links.${row}.url`]
}

export const NOTE_LABELS: Record<NoteField, string> = {
  ...LABELS,
  ...ofEachLink((row) => [`Name of link ${row + 1}`, `Address of link ${row + 1}`]),
}

/** The fields that are not folded away. */
export const FIRST_FIELDS: readonly NoteField[] = ['note', 'own_fit', 'still_weighing']
export const FOLDED_FIELDS = (Object.keys(NOTE_LABELS) as NoteField[]).filter(
  (name) => !FIRST_FIELDS.includes(name),
)

const PAYS = ['pay_to_ask', 'pay_asked', 'posted_pay_low', 'posted_pay_high'] as const
const COUNTS = [
  'workplace_rating.given_by',
  'application_form.written_answers',
  'application_form.long_answers',
] as const

const SAID_OF_A_RATING = [
  'workplace_rating.given_by',
  'workplace_rating.whose',
  'workplace_rating.url',
] as const

const RANGES: readonly (readonly [PlainField, number, number])[] = [
  ...PAYS.map((name) => [name, 1, MAX_PAY_USD] as const),
  ['office_days', 1, DAYS_ON_SITE],
  ...COUNTS.map((name) => [name, 0, MAX_COUNT] as const),
]

// The service counts each question itself, since the field holds many.
const LONGEST: Partial<Record<NoteField, number>> = {
  note: MAX_JOB_NOTE_LENGTH,
  still_weighing: MAX_NOTE_LINE_LENGTH,
  technologies: MAX_NOTE_LINE_LENGTH,
  agency: MAX_JOB_DETAIL_LENGTH,
  'workplace_rating.whose': MAX_JOB_DETAIL_LENGTH,
  'workplace_rating.url': LONGEST_ADDRESS,
  ...ofEachLink(() => [MAX_JOB_DETAIL_LENGTH, LONGEST_ADDRESS]),
}

export function typedFrom(kept: JobNote): TypedNote {
  const rating = kept.workplace_rating
  const form = kept.application_form
  return {
    note: kept.note ?? '',
    own_fit: String(kept.own_fit ?? ''),
    still_weighing: kept.still_weighing ?? '',
    pay_to_ask: amountText(kept.pay_to_ask),
    pay_asked: amountText(kept.pay_asked),
    posted_pay_low: amountText(kept.posted_pay_low),
    posted_pay_high: amountText(kept.posted_pay_high),
    office_days: amountText(kept.office_days),
    must_move: kept.must_move === null ? '' : kept.must_move ? 'yes' : 'no',
    agency: kept.agency ?? '',
    technologies: kept.technologies ?? '',
    'workplace_rating.score': String(rating?.score ?? ''),
    'workplace_rating.given_by': amountText(rating?.given_by ?? null),
    'workplace_rating.whose': rating?.whose ?? '',
    'workplace_rating.url': rating?.url ?? '',
    'application_form.questions': questionLines(kept),
    'application_form.written_answers': amountText(form?.written_answers ?? null),
    'application_form.long_answers': amountText(form?.long_answers ?? null),
    'application_form.read_on': form?.read_on ?? '',
    ...ofEachLink((row) => {
      const link = kept.further_links?.[row]
      return [link?.name ?? '', link?.url ?? '']
    }),
  }
}

/**
 * The note to put in the place of `kept`: each part of which a field was `changed` as it is
 * typed, and every other part as `kept` has it. A rating is one part, and so are the links.
 */
export function noteSaid(typed: TypedNote, changed: readonly NoteField[], kept: JobNote): JobNote {
  const part = <Name extends keyof JobNote>(name: Name, says: () => JobNote[Name]): JobNote[Name] =>
    changed.some((field) => field === name || field.startsWith(`${name}.`)) ? says() : kept[name]
  return {
    note: part('note', () => textIn(typed.note)),
    own_fit: part('own_fit', () => numberIn(typed.own_fit)),
    still_weighing: part('still_weighing', () => textIn(typed.still_weighing)),
    pay_to_ask: part('pay_to_ask', () => numberIn(typed.pay_to_ask)),
    pay_asked: part('pay_asked', () => numberIn(typed.pay_asked)),
    posted_pay_low: part('posted_pay_low', () => numberIn(typed.posted_pay_low)),
    posted_pay_high: part('posted_pay_high', () => numberIn(typed.posted_pay_high)),
    office_days: part('office_days', () => numberIn(typed.office_days)),
    must_move: part('must_move', () => (typed.must_move === '' ? null : typed.must_move === 'yes')),
    agency: part('agency', () => textIn(typed.agency)),
    technologies: part('technologies', () => textIn(typed.technologies)),
    workplace_rating: part('workplace_rating', () => ratingIn(typed)),
    application_form: part('application_form', () => formIn(typed, changed, kept.application_form)),
    further_links: part('further_links', () => {
      const links = linkRows(typed).map((row) => {
        const [name, url] = linkFields(row)
        return { name: typed[name], url: typed[url] }
      })
      return links.length === 0 ? null : links
    }),
  }
}

/** What the page can tell is wrong before it sends anything. */
export function wrongWith(typed: TypedNote, opened: TypedNote): Problems {
  const problems: Problems = {}
  for (const [name, most] of Object.entries(LONGEST) as [NoteField, number][]) {
    const length = lengthOf(asStored(typed[name]))
    if (length > most) {
      problems[name] = whyNothingHappens('save', length, most)
    }
  }
  for (const [name, least, most] of RANGES) {
    if (typed[name].trim() !== '' && wholeNumberFrom(typed[name], least, most) === null) {
      problems[name] = `Give a whole number from ${least} to ${grouped(most)}, or clear the field.`
    }
  }
  const score = typed['workplace_rating.score']
  if (score.trim() === '') {
    if (SAID_OF_A_RATING.some((name) => textIn(typed[name]) !== null)) {
      problems['workplace_rating.score'] = 'Give the rating too, or clear what is said of it.'
    }
  } else if (scoreFrom(score) === null) {
    problems['workplace_rating.score'] =
      `Give a number from 0 to ${HIGHEST_WORKPLACE_RATING}, such as 4.1, or clear the field.`
  }
  const readOn = 'application_form.read_on'
  if (typed[readOn] !== '' && typed[readOn] !== opened[readOn] && isToCome(typed[readOn])) {
    problems[readOn] = DAY_TO_COME
  }
  return problems
}

/**
 * The service's refusals, each by the field of the form that it is shown beside. A link is
 * refused by its place among those sent, which leaves out the empty rows. The rule about
 * the whole note is that of the two ends of the posted pay, and the one about all that the
 * form asks is that of how many answers are long.
 */
export function refusedBeside(refused: Problems, typed: TypedNote): Problems {
  const rows = linkRows(typed)
  const beside = (path: string): string => {
    const [part, place, ...rest] = path.split('.')
    if (path === '') {
      return 'posted_pay_low'
    }
    if (path === 'application_form') {
      return 'application_form.long_answers'
    }
    if (part === 'application_form' && place === 'questions') {
      return 'application_form.questions'
    }
    return part === 'further_links' ? [part, rows[Number(place)], ...rest].join('.') : path
  }
  const shown: Problems = {}
  for (const [path, says] of Object.entries(refused)) {
    shown[beside(path)] ??= says
  }
  return shown
}

function ofEachLink<Value>(values: (row: number) => [name: Value, url: Value]): Record<LinkField, Value> {
  return Object.fromEntries(
    LINK_ROWS.flatMap((row) => {
      const [name, url] = linkFields(row)
      const [ofName, ofUrl] = values(row)
      return [
        [name, ofName],
        [url, ofUrl],
      ]
    }),
  )
}

/** The rows of links in which something is typed. */
export function linkRows(typed: TypedNote): number[] {
  return LINK_ROWS.filter((row) => linkFields(row).some((name) => textIn(typed[name]) !== null))
}

function amountText(amount: number | null): string {
  return amount === null ? '' : grouped(amount)
}

// A question can have lines of its own, and has one here.
function questionLines(kept: JobNote): string {
  const questions = kept.application_form?.questions ?? []
  return questions.map((question) => question.replaceAll(/\s*\n\s*/g, ' ')).join('\n')
}

function textIn(typed: string): string | null {
  return asStored(typed) === '' ? null : typed
}

/** The number of a field that `wrongWith` let through. */
function numberIn(typed: string): number | null {
  return wholeNumberFrom(typed, 0, Number.MAX_SAFE_INTEGER)
}

function scoreFrom(typed: string): number | null {
  const score = /^\d+(?:\.\d+)?$/.test(typed.trim()) ? Number(typed) : NaN
  return score <= HIGHEST_WORKPLACE_RATING ? score : null
}

function ratingIn(typed: TypedNote): JobNote['workplace_rating'] {
  const score = scoreFrom(typed['workplace_rating.score'])
  return score === null
    ? null
    : {
        score,
        given_by: numberIn(typed['workplace_rating.given_by']),
        whose: textIn(typed['workplace_rating.whose']),
        url: textIn(typed['workplace_rating.url']),
      }
}

function formIn(
  typed: TypedNote,
  changed: readonly NoteField[],
  kept: JobNote['application_form'],
): JobNote['application_form'] {
  const field = <Name extends keyof Asked>(name: Name, says: (typed: string) => Asked[Name]) => {
    const path = `application_form.${name}` as const
    return changed.includes(path) ? says(typed[path]) : (kept?.[name] ?? null)
  }
  return {
    questions: field('questions', (lines) =>
      asStored(lines)
        .split('\n')
        .filter((line) => textIn(line) !== null),
    ),
    written_answers: field('written_answers', numberIn),
    long_answers: field('long_answers', numberIn),
    read_on: field('read_on', (day) => day || null),
  }
}
