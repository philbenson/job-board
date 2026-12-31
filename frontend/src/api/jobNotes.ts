import {
  type Check,
  fieldsOf,
  isDay,
  isScore,
  isText,
  isYesOrNo,
  orNull,
  passes,
} from './checks.ts'
import { isNoSuchLead, NO_LONGER_A_LEAD } from './leadRefused.ts'
import { type RefusedFields, refusedFields } from './refusals.ts'
import { type GetToken, type Outcome, request } from './request.ts'
import type { components, paths } from './schema.ts'
import { isCount, isNumber, listOf } from './writings.ts'

type NoteRoute = paths['/leads/{posting_id}/note']['get']

/** What the person keeps beside a job, each part null where they keep none. */
export type JobNote = NoteRoute['responses'][200]['content']['application/json']

type Part = components['schemas']

export const NOTHING_NOTED: JobNote = {
  note: null,
  own_fit: null,
  still_weighing: null,
  pay_to_ask: null,
  pay_asked: null,
  posted_pay_low: null,
  posted_pay_high: null,
  office_days: null,
  must_move: null,
  agency: null,
  technologies: null,
  workplace_rating: null,
  application_form: null,
  further_links: null,
}

const RATING_FIELDS: Record<keyof Part['WorkplaceRating'], Check> = {
  score: Number.isFinite,
  given_by: orNull(isCount),
  whose: orNull(isText),
  url: orNull(isText),
}

const FORM_FIELDS: Record<keyof Part['ApplicationForm'], Check> = {
  questions: orNull(listOf(isText)),
  written_answers: orNull(isCount),
  long_answers: orNull(isCount),
  read_on: orNull(isDay),
}

const LINK_FIELDS: Record<keyof Part['FurtherLink'], Check> = { name: isText, url: isText }

const NOTE_FIELDS: Record<keyof JobNote, Check> = {
  note: orNull(isText),
  own_fit: orNull(isScore),
  still_weighing: orNull(isText),
  pay_to_ask: orNull(isNumber),
  pay_asked: orNull(isNumber),
  posted_pay_low: orNull(isNumber),
  posted_pay_high: orNull(isNumber),
  office_days: orNull(isNumber),
  must_move: orNull(isYesOrNo),
  agency: orNull(isText),
  technologies: orNull(isText),
  workplace_rating: orNull((value) => passes(value, RATING_FIELDS)),
  application_form: orNull((value) => passes(value, FORM_FIELDS)),
  further_links: orNull(listOf((value) => passes(value, LINK_FIELDS))),
}

/**
 * `kept` is null when nothing is kept beside the job, as after the note was emptied in
 * another tab. A job that is no longer theirs has no note either, since one with a note
 * stays theirs.
 */
export function readJobNote(
  getToken: GetToken,
  postingId: number,
  signal: AbortSignal,
): Promise<Outcome<{ kept: JobNote | null }>> {
  return request<{ kept: JobNote | null }>({
    getToken,
    path: `/leads/${postingId}/note`,
    signal,
    read: (status, body) => {
      if (isNoSuchLead(status, body)) {
        return { kept: null }
      }
      return noteIn(status, body)
    },
  })
}

/** Puts `note` in the place of all that is kept beside the job, and gives what is there then. */
export function writeJobNote(
  getToken: GetToken,
  postingId: number,
  note: JobNote,
  signal: AbortSignal,
): Promise<Outcome<{ kept: JobNote | null } | RefusedFields>> {
  return request<{ kept: JobNote | null } | RefusedFields>({
    getToken,
    path: `/leads/${postingId}/note`,
    method: 'PUT',
    json: note,
    signal,
    read: (status, body) => {
      if (isNoSuchLead(status, body)) {
        return { refused: NO_LONGER_A_LEAD }
      }
      return noteIn(status, body) ?? refusedFields(status, body)
    },
  })
}

function noteIn(status: number, body: unknown): { kept: JobNote | null } | null {
  if (status !== 200 || !passes(body, NOTE_FIELDS)) {
    return null
  }
  const saysSomething = Object.values(fieldsOf(body) ?? {}).some((part) => part !== null)
  return { kept: saysSomething ? (body as JobNote) : null }
}
