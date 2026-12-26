import { type Check, isDate, isText, isYesOrNo, orNull, passes, wholeFrom } from './checks.ts'
import type { GetToken } from './request.ts'
import type { components, paths } from './schema.ts'
import {
  type Read,
  STANDING_FIELDS,
  type ThrownAway,
  askHowItStands,
  askToThrowAway,
  isCount,
  isNumber,
  listOf,
} from './writings.ts'

type ResumeRoute = paths['/leads/{posting_id}/resume']
type TextRoute = paths['/leads/{posting_id}/resume/text']

/** The person's resume tailored for a job as it stands, and how many more they may ask for. */
export type ResumeOfJob = ResumeRoute['get']['responses'][200]['content']['application/json']

/** A resume cut and ordered for a job, kept until the next for it is written or it is thrown away. */
export type WrittenResume = NonNullable<ResumeOfJob['resume']>

export type TailoredLine = WrittenResume['sections'][number]['lines'][number]

/** Which resume a page shows, and how often its person had changed it by then. */
type AsShown = components['schemas']['AsShown']

type TheirText = TextRoute['put']['requestBody']['content']['application/json']

const LINE_FIELDS: Record<keyof TailoredLine, Check> = {
  text: isText,
  rests_on: listOf(isNumber),
  own_words: isYesOrNo,
}

const SECTION_FIELDS: Record<keyof WrittenResume['sections'][number], Check> = {
  heading: isText,
  lines: listOf((value) => passes(value, LINE_FIELDS)),
}

const WRITTEN_FIELDS: Record<keyof WrittenResume, Check> = {
  id: isNumber,
  source: listOf(isText),
  contact: listOf(isNumber),
  sections: listOf((value) => passes(value, SECTION_FIELDS)),
  replaced: isCount,
  left_out: isCount,
  headings_replaced: isCount,
  resume_read_at: isDate,
  changed: isYesOrNo,
  text: isText,
  edited: orNull(isText),
  edits: isCount,
}

/**
 * Whether it is one with every line it names there. A line that rested on none,
 * or on one that the page has not got, would be shown with nothing to hold it to.
 */
const isWritten: Check = (value) => {
  if (!passes(value, WRITTEN_FIELDS)) {
    return false
  }
  const { source, contact, sections } = value as WrittenResume
  const areThere = listOf(wholeFrom(1, source.length))
  return (
    areThere(contact) &&
    sections.every(({ lines }) =>
      lines.every(({ rests_on }) => rests_on.length > 0 && areThere(rests_on)),
    )
  )
}

const RESUME_FIELDS: Record<keyof ResumeOfJob, Check> = {
  resume: orNull(isWritten),
  ...STANDING_FIELDS,
}

const isResumeOfJob: Check = (body) => passes(body, RESUME_FIELDS)

const asShown = ({ id, edits }: WrittenResume): AsShown => ({ resume: id, edits })

/** Reads the signed-in person's resume tailored for a job, as askHowItStands says. */
export function fetchTailoredResume(
  getToken: GetToken,
  postingId: number,
  signal?: AbortSignal,
): Promise<Read<ResumeOfJob>> {
  return askHowItStands(getToken, { method: 'GET', path: `${postingId}/resume` }, isResumeOfJob, signal)
}

/**
 * Has the person's resume tailored for a job, in the place of `shown` if there
 * is one: the service refuses it when that one holds changes of theirs that the
 * page does not show. Resolves to it as being written, or as askHowItStands says.
 */
export function writeTailoredResume(
  getToken: GetToken,
  postingId: number,
  shown: WrittenResume | null,
  signal?: AbortSignal,
): Promise<Read<ResumeOfJob>> {
  const body = shown === null ? undefined : asShown(shown)
  const request = { method: 'POST', path: `${postingId}/resume`, body } as const
  return askHowItStands(getToken, request, isResumeOfJob, signal)
}

/**
 * Saves the person's own text of the resume shown, or null to go back to what
 * was written. Resolves to it as the service kept it, or as askHowItStands says.
 */
export function saveTailoredResumeEdit(
  getToken: GetToken,
  postingId: number,
  shown: WrittenResume,
  text: string | null,
  signal?: AbortSignal,
): Promise<Read<ResumeOfJob>> {
  const body: TheirText = { ...asShown(shown), text }
  const request = { method: 'PUT', path: `${postingId}/resume/text`, body } as const
  return askHowItStands(getToken, request, isResumeOfJob, signal)
}

/** Throws away the resume shown, and none written or changed since. */
export function throwTailoredResumeAway(
  getToken: GetToken,
  postingId: number,
  shown: WrittenResume,
  signal?: AbortSignal,
): Promise<ThrownAway> {
  const { resume, edits } = asShown(shown)
  return askToThrowAway(getToken, `${postingId}/resume?resume=${resume}&edits=${edits}`, signal)
}
