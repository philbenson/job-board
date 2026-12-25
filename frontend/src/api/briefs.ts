import { type Check, isDate, isText, isYesOrNo, orNull, passes } from './checks.ts'
import type { GetToken } from './request.ts'
import type { paths } from './schema.ts'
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

type BriefRoute = paths['/leads/{posting_id}/brief']

/** The person's brief about a job as it stands, and how many more they may ask for. */
export type BriefOfJob = BriefRoute['get']['responses'][200]['content']['application/json']

/** What a model wrote about a job, kept until the next about it is written or it is thrown away. */
export type WrittenBrief = NonNullable<BriefOfJob['brief']>

const FIT_FIELDS: Record<keyof WrittenBrief['fits'][number], Check> = {
  asked: isText,
  have: isText,
  words: isText,
  found_in: (value) => value === 'resume' || value === 'profile',
}

const GAP_FIELDS: Record<keyof WrittenBrief['gaps'][number], Check> = {
  asked: isText,
  say: isText,
}

const WRITTEN_FIELDS: Record<keyof WrittenBrief, Check> = {
  id: isNumber,
  job: listOf(isText),
  fits: listOf((value) => passes(value, FIT_FIELDS)),
  gaps: listOf((value) => passes(value, GAP_FIELDS)),
  questions: listOf(isText),
  not_said: listOf(isText),
  dropped: isCount,
  posting_read_at: isDate,
  changed: isYesOrNo,
}

const BRIEF_FIELDS: Record<keyof BriefOfJob, Check> = {
  brief: orNull((value) => passes(value, WRITTEN_FIELDS)),
  ...STANDING_FIELDS,
}

const isBriefOfJob: Check = (body) => passes(body, BRIEF_FIELDS)

/** Reads the signed-in person's brief about a job, as askHowItStands says. */
export function fetchBrief(
  getToken: GetToken,
  postingId: number,
  signal?: AbortSignal,
): Promise<Read<BriefOfJob>> {
  return askHowItStands(getToken, { method: 'GET', path: `${postingId}/brief` }, isBriefOfJob, signal)
}

/** Has a brief about a job written. Resolves to it as being written, or as askHowItStands says. */
export function writeBrief(
  getToken: GetToken,
  postingId: number,
  signal?: AbortSignal,
): Promise<Read<BriefOfJob>> {
  return askHowItStands(getToken, { method: 'POST', path: `${postingId}/brief` }, isBriefOfJob, signal)
}

/** Throws away the brief about a job that `briefId` names, and none written since. */
export function throwBriefAway(
  getToken: GetToken,
  postingId: number,
  briefId: number,
  signal?: AbortSignal,
): Promise<ThrownAway> {
  return askToThrowAway(getToken, `${postingId}/brief?brief=${briefId}`, signal)
}
