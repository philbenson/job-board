import {
  COMPANY_SIZE_NAMES,
  STATE_NAMES,
  type CompanySize,
  type StateCode,
} from '../../api/profile.ts'

/** A value a control sends, with the words it shows for it. */
export type Choice<Value extends string> = readonly [Value, string]

export const STATE_CHOICES: readonly Choice<StateCode>[] = (
  Object.entries(STATE_NAMES) as [StateCode, string][]
).toSorted(([, one], [, other]) => one.localeCompare(other, 'en'))

/**
 * Days a week in an office, from one to the `DAYS_ON_SITE` of profileLimits.ts. No test
 * holds this list to that limit.
 */
export const DAY_CHOICES: readonly Choice<string>[] = [
  ['1', '1'],
  ['2', '2'],
  ['3', '3'],
  ['4', '4'],
  ['5', '5 (on site)'],
]

/** Smallest first. */
export const SIZE_CHOICES: readonly Choice<CompanySize>[] = Object.entries(
  COMPANY_SIZE_NAMES,
) as [CompanySize, string][]
