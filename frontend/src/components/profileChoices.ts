import {
  COMPANY_SIZE_NAMES,
  STATE_NAMES,
  type CompanySize,
  type StateCode,
} from '../api/profile.ts'

/** A value a control sends, with the words it shows for it. */
export type Choice<Value extends string> = readonly [Value, string]

/** Every state the backend takes, by name, in the order of the names. */
export const STATE_CHOICES: readonly Choice<StateCode>[] = (
  Object.entries(STATE_NAMES) as [StateCode, string][]
).toSorted(([, one], [, other]) => one.localeCompare(other, 'en'))

/** Days a week in an office, from one to the backend's full week on site. */
export const DAY_CHOICES: readonly Choice<string>[] = [
  ['1', '1'],
  ['2', '2'],
  ['3', '3'],
  ['4', '4'],
  ['5', '5 (on site)'],
]

/** Every company size the backend takes, smallest first. */
export const SIZE_CHOICES: readonly Choice<CompanySize>[] = Object.entries(
  COMPANY_SIZE_NAMES,
) as [CompanySize, string][]

/**
 * The lowest score the person would want a brief from, which nothing acts on yet:
 * 1 to the backend's top score of 5, after no briefs at all, sent as null.
 */
export const BRIEF_CHOICES: readonly Choice<string>[] = [
  ['', 'No briefs'],
  ['1', '1'],
  ['2', '2'],
  ['3', '3'],
  ['4', '4'],
  ['5', '5'],
]
