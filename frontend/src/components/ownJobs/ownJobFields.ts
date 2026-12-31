import type { Correction, OwnJobAsSaid } from '../../api/ownJobs.ts'
import { LONGEST_ADDRESS, MAX_JOB_DETAIL_LENGTH, MAX_JOB_TEXT_LENGTH } from '../../api/serviceLimits.ts'
import { asStored } from '../controls/storedText.ts'
import type { Problems } from '../controls/useFormFields.ts'
import { whyNothingHappens } from '../controls/whyNothingHappens.ts'
import { DAY_TO_COME, dayGivenToField, isToCome } from '../wording/dayText.ts'
import { lengthOf } from '../wording/textAndNumbers.ts'

/** A field of the form, by the name it is sent by. The day a job closed has a form of its own. */
export type JobField = Exclude<keyof Correction, 'closed_on'>

export type TypedJob = Record<JobField, string>

export const JOB_LABELS: TypedJob = {
  title: 'Title',
  company: 'Company',
  description: 'Text of the posting',
  location: 'Place',
  workplace: 'Workplace',
  pay_summary: 'Pay, in the posting’s own words',
  url: 'Address of the posting',
  published_on: 'Day it was published',
  found_on: 'Day you found it',
}

export const NOTHING_TYPED: TypedJob = {
  title: '',
  company: '',
  description: '',
  location: '',
  workplace: '',
  pay_summary: '',
  url: '',
  published_on: '',
  found_on: '',
}

/** The fields that a rating reads: `_WHAT_A_RATING_READS` in the backend's postings/own.py. */
export const READ_BY_A_RATING: ReadonlySet<JobField> = new Set([
  'title',
  'company',
  'description',
  'location',
  'workplace',
  'pay_summary',
])

const DAYS = ['published_on', 'found_on'] as const
const MOST: Partial<Record<JobField, number>> = {
  title: MAX_JOB_DETAIL_LENGTH,
  company: MAX_JOB_DETAIL_LENGTH,
  location: MAX_JOB_DETAIL_LENGTH,
  pay_summary: MAX_JOB_DETAIL_LENGTH,
  description: MAX_JOB_TEXT_LENGTH,
  url: LONGEST_ADDRESS,
}

export function typedFrom(job: OwnJobAsSaid): TypedJob {
  return {
    title: job.title,
    company: job.company,
    description: job.description ?? '',
    location: job.location ?? '',
    workplace: job.workplace ?? '',
    pay_summary: job.pay_summary ?? '',
    url: job.url ?? '',
    published_on: job.published_at === null ? '' : dayGivenToField(job.published_at),
    found_on: dayGivenToField(job.found_at),
  }
}

/**
 * What the page can tell is wrong before it sends anything. `opened` is the job that is
 * corrected: a day it came with is never refused, since it may have been saved where the
 * date was already the next.
 */
export function wrongWith(typed: TypedJob, opened: TypedJob | null): Problems {
  const problems: Problems = {}
  for (const [name, most] of Object.entries(MOST) as [JobField, number][]) {
    const length = lengthOf(asStored(typed[name]))
    if (length > most) {
      problems[name] = whyNothingHappens('save', length, most)
    }
  }
  if (asStored(typed.title) === '') {
    problems.title = 'Give the job’s title.'
  }
  if (asStored(typed.company) === '') {
    problems.company = 'Say which company it is at.'
  }
  for (const day of DAYS) {
    if (typed[day] !== '' && typed[day] !== opened?.[day] && isToCome(typed[day])) {
      problems[day] = DAY_TO_COME
    }
  }
  if (opened !== null && typed.found_on === '') {
    problems.found_on = 'Choose the day you found it.'
  }
  return problems
}

/** What is said of a job by the `names` fields, null where one is empty. */
export function saidBy(typed: TypedJob, names: readonly JobField[]): Correction {
  // The type of each is checked by the service, which refuses a field by its name.
  return Object.fromEntries(
    names.map((name) => [name, asStored(typed[name]) === '' ? null : typed[name]]),
  )
}
