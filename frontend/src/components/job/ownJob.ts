import { dayGiven, dayOfMoment } from '../wording/dayText.ts'

/**
 * Whether the person added the job themselves, so that no board says anything of it.
 * The backend names that source in table_codes.py.
 */
export function isOwnJob({ source }: { source: string }): boolean {
  return source === 'own'
}

/** When a job was published or closed: the day the person gave, if they added the job. */
export function dayOfJob(job: { source: string }, moment: string): string {
  return isOwnJob(job) ? dayGiven(moment) : dayOfMoment(moment)
}
