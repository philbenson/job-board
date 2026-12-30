import type { WrittenResume } from '../../api/tailoredResumes.ts'
import { dayOfMoment } from '../wording/dayText.ts'

const READ_EACH_LINE =
  'Read each line against your own before you send it. Look for a degree, a job title or an employer you never had.'

export const WHAT_WAS_CHECKED = `${READ_EACH_LINE} Each line the model wrote was checked for numbers, names and job titles that are not in the lines it came from, and for a “no” or a “helped” that it leaves out. The check compares words and not meanings, so a line can still say you have a degree you only began, claim more than you did, join two true things into a false one, or leave out something that matters.`

/**
 * Whose text a tailored resume is comes before anything else that is said of it. The
 * advice to read each line is repeated here for their own text: `LeadResume` then folds
 * away the lines a model wrote, and WHAT_WAS_CHECKED with them, but the person may have
 * kept some of those lines in theirs.
 */
export function writtenFromResume({ resume_read_at, changed, edited }: WrittenResume): string {
  const from = `the text of your resume as it was on ${dayOfMoment(resume_read_at)}`
  if (edited !== null) {
    const theirs = `This is your own text. Nothing checks it against your resume. You began from what a model wrote from ${from}.`
    const since = changed ? ' The text of your resume has been changed or removed since then.' : ''
    return `${theirs}${since} ${READ_EACH_LINE}`
  }
  const written = `Written by a model from ${from}, and it may be wrong.`
  return changed
    ? `${written} That text has been changed or removed since then, and this was not written again.`
    : written
}

/**
 * One sentence for each thing the service did to what the model wrote, so that the
 * person is told of all of them.
 */
export function notKept({ replaced, left_out, headings_replaced }: WrittenResume): string[] {
  const said: string[] = []
  if (replaced > 0) {
    said.push(
      `${counted(replaced, 'line')} did not pass the check, so your own words are shown instead, and are marked.`,
    )
  }
  if (left_out > 0) {
    const because = 'named no line of your resume, held nothing, or went past the most that is kept.'
    said.push(
      left_out === 1
        ? `1 thing was left out: it ${because}`
        : `${left_out} things were left out: each ${because}`,
    )
  }
  if (headings_replaced > 0) {
    said.push(
      headings_replaced === 1
        ? '1 heading was neither yours nor a common one, and was replaced by “Other”.'
        : `${headings_replaced} headings were neither yours nor common ones, and were replaced by “Other”.`,
    )
  }
  return said
}

export function resumeAsText({ edited, text }: WrittenResume): string {
  return edited ?? text
}

function counted(count: number, what: string): string {
  return count === 1 ? `1 ${what}` : `${count} ${what}s`
}
