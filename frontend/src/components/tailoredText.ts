import type { WrittenResume } from '../api/tailoredResumes.ts'
import { dateText } from './dateText.ts'

/** What the check of a tailored resume looked for, and what it cannot see. */
export const WHAT_WAS_CHECKED =
  'Read each line against your own before you send it. Each line the model wrote was checked for numbers, names and job titles that are not in the lines it came from. The check compares words and not meanings, so a line can still claim more than you did, join two true things into a false one, or leave out something that matters.'

/** What a tailored resume was written from and when, and that this is another text by now if it is. */
export function writtenFromResume({ resume_read_at, changed }: WrittenResume): string {
  const from = `Written by a model from the text of your resume as it was on ${dateText(resume_read_at)}, and it may be wrong.`
  return changed
    ? `${from} That text has been changed or removed since then, and this was not written again.`
    : from
}

/** What the service did not keep as the model wrote it: each by what was done, and none left out. */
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

/** What stands of it, to be sent: their own text once they changed it, or else what was written. */
export function resumeAsText({ edited, text }: WrittenResume): string {
  return edited ?? text
}

function counted(count: number, what: string): string {
  return count === 1 ? `1 ${what}` : `${count} ${what}s`
}
