import {
  type Check,
  fieldsOf,
  isDate,
  isFit,
  isOneOf,
  isScore,
  isText,
  isYesOrNo,
  orNull,
  passes,
} from './checks.ts'
import { isNoSuchLead } from './leadRefused.ts'
import { LIST_LIMIT_MS, WORKPLACE_NAMES } from './leads.ts'
import { type RefusedFields, refusedFields } from './refusals.ts'
import { type GetToken, type Outcome, type Refused, request } from './request.ts'
import type { paths } from './schema.ts'

type ListRoute = paths['/own-jobs']
type JobRoute = paths['/own-jobs/{posting_id}']

/** A page of the jobs that the person added, the newest found first. */
export type OwnJobsBody = ListRoute['get']['responses'][200]['content']['application/json']

/** One of them as it is listed: without its text, and with how it stands. */
export type ListedOwnJob = OwnJobsBody['jobs'][number]

/** One of them as the person gave it, to be corrected. */
export type OwnJobAsSaid = JobRoute['get']['responses'][200]['content']['application/json']

export type JobToAdd = ListRoute['post']['requestBody']['content']['application/json']

/** What is left out stays as it was, and null takes a detail away. */
export type Correction = JobRoute['patch']['requestBody']['content']['application/json']

/** What names a job that was added or corrected. */
export type NamedOwnJob = ListRoute['post']['responses'][201]['content']['application/json']

export type RemovalRefusedBody = JobRoute['delete']['responses'][409]['content']['application/json']

/** `updates` is how many a removal would lose, when that is more than the person was told. */
export type OwnJobRemoved = 'removed' | (Refused & { updates: number })

export const NO_LONGER_THERE =
  'This job was removed somewhere else, so it can no longer be changed.'

const SCORINGS: Record<ListedOwnJob['scoring'], true> = {
  no_text: true,
  not_yet: true,
  scored: true,
  unreadable: true,
}
const MARKS: Record<NonNullable<ListedOwnJob['marked']>, true> = { applied: true, passed: true }

const NAME_FIELDS: Record<keyof NamedOwnJob, Check> = {
  posting_id: Number.isInteger,
  title: isText,
  company: isText,
}

const LISTED_FIELDS: Record<keyof ListedOwnJob, Check> = {
  ...NAME_FIELDS,
  location: orNull(isText),
  url: orNull(isText),
  found_at: isDate,
  closed_at: orNull(isDate),
  scoring: (value) => isOneOf(value, SCORINGS),
  score: orNull(isScore),
  fit: orNull(isFit),
  marked: orNull((value) => isOneOf(value, MARKS)),
  on_a_board: isYesOrNo,
}

const SAID_FIELDS: Record<keyof OwnJobAsSaid, Check> = {
  ...NAME_FIELDS,
  location: orNull(isText),
  workplace: orNull((value) => isOneOf(value, WORKPLACE_NAMES)),
  url: orNull(isText),
  description: orNull(isText),
  pay_summary: orNull(isText),
  found_at: isDate,
  published_at: orNull(isDate),
  closed_at: orNull(isDate),
  rated: isYesOrNo,
}

export function readOwnJobs(
  getToken: GetToken,
  offset: number,
  signal: AbortSignal,
): Promise<Outcome<{ items: ListedOwnJob[]; total: number }>> {
  return request({
    getToken,
    path: `/own-jobs?offset=${offset}`,
    signal,
    limitMs: LIST_LIMIT_MS,
    read: (status, body) => {
      const { jobs, total } = (status === 200 ? fieldsOf<OwnJobsBody>(body) : null) ?? {}
      return Array.isArray(jobs) &&
        jobs.every((job): job is ListedOwnJob => passes(job, LISTED_FIELDS)) &&
        Number.isInteger(total)
        ? { items: jobs, total: total as number }
        : null
    },
  })
}

/** `job` is null once it is gone, as after it was removed in another tab. */
export function readOwnJob(
  getToken: GetToken,
  postingId: number,
  signal: AbortSignal,
): Promise<Outcome<{ job: OwnJobAsSaid | null }>> {
  return request<{ job: OwnJobAsSaid | null }>({
    getToken,
    path: `/own-jobs/${postingId}`,
    signal,
    read: (status, body) => {
      if (isNoSuchLead(status, body)) {
        return { job: null }
      }
      return status === 200 && passes(body, SAID_FIELDS) ? { job: body as OwnJobAsSaid } : null
    },
  })
}

/** Refused, by the name of the first, when they have a job of the same words. */
export function addOwnJob(
  getToken: GetToken,
  toAdd: JobToAdd,
  signal: AbortSignal,
): Promise<Outcome<{ job: NamedOwnJob } | RefusedFields>> {
  return request<{ job: NamedOwnJob } | RefusedFields>({
    getToken,
    path: '/own-jobs',
    method: 'POST',
    json: toAdd,
    signal,
    read: (status, body) => (status === 201 ? named(body) : refusedFields(status, body)),
  })
}

export function correctOwnJob(
  getToken: GetToken,
  postingId: number,
  correction: Correction,
  signal: AbortSignal,
): Promise<Outcome<{ job: NamedOwnJob } | RefusedFields>> {
  return request<{ job: NamedOwnJob } | RefusedFields>({
    getToken,
    path: `/own-jobs/${postingId}`,
    method: 'PATCH',
    json: correction,
    signal,
    read: (status, body) => {
      if (isNoSuchLead(status, body)) {
        return { refused: NO_LONGER_THERE }
      }
      return status === 200 ? named(body) : refusedFields(status, body)
    },
  })
}

/**
 * "removed" also when it had already gone. `losing` is how many updates of their
 * application the person was told would go with it: the service refuses to lose more.
 */
export function removeOwnJob(
  getToken: GetToken,
  postingId: number,
  losing: number,
  signal: AbortSignal,
): Promise<Outcome<OwnJobRemoved>> {
  return request<OwnJobRemoved>({
    getToken,
    path: `/own-jobs/${postingId}${losing > 0 ? `?losing=${losing}` : ''}`,
    method: 'DELETE',
    signal,
    read: (status, body) => {
      if (status === 204 || isNoSuchLead(status, body)) {
        return 'removed'
      }
      const refusal = fieldsOf<RemovalRefusedBody>(body)
      return status === 409 &&
        typeof refusal?.detail === 'string' &&
        Number.isInteger(refusal.updates)
        ? { refused: refusal.detail, updates: Number(refusal.updates) }
        : null
    },
  })
}

function named(body: unknown): { job: NamedOwnJob } | null {
  return passes(body, NAME_FIELDS) ? { job: body as NamedOwnJob } : null
}
