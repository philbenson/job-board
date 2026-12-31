import type { ReactNode } from 'react'
import type { JobNote } from '../../api/jobNotes.ts'
import { HIGHEST_WORKPLACE_RATING } from '../../api/serviceLimits.ts'
import { dayText } from '../wording/dayText.ts'
import { grouped } from '../wording/textAndNumbers.ts'
import { dollars, postedPayWords } from './payText.ts'
import { ownFitFact } from './scoreText.ts'
import { WebLink } from './WebLink.tsx'

/** Said beside a note, and by the field it is typed in: `docs/personal-data.md` says more. */
export const NOTE_GOES_TO =
  'When you ask a question about your leads, the company whose model key you use can be sent this note. The web addresses in it that begin with https:// or www. are left out. The note is sent to a model for nothing else.'

export function stillWeighingText(reason: string): string {
  return `Still weighing: ${reason}`
}

/** What is kept in the short parts of a note, a line each, in the order a job is weighed. */
export function noteLines(kept: JobNote): ReactNode[] {
  const { still_weighing, pay_to_ask, pay_asked, office_days, agency, technologies } = kept
  const lines: ReactNode[] = [
    ownFitFact(kept.own_fit),
    still_weighing !== null && stillWeighingText(still_weighing),
    pay_to_ask !== null && `You mean to ask for ${dollars(pay_to_ask)} a year`,
    pay_asked !== null && `You asked for ${dollars(pay_asked)} a year`,
    postedPayWords(kept.posted_pay_low, kept.posted_pay_high),
    office_days !== null && `${counted(office_days, 'day')} a week in the office`,
    kept.must_move !== null && `You would ${kept.must_move ? '' : 'not '}have to move`,
    agency !== null && `Recruiting agency: ${agency}`,
    technologies !== null && `Technologies: ${technologies}`,
    kept.workplace_rating !== null && ratingLine(kept.workplace_rating),
    ...(kept.application_form === null ? [] : formLines(kept.application_form)),
  ]
  return lines.filter((line) => line !== false)
}

function ratingLine({
  score,
  given_by,
  whose,
  url,
}: NonNullable<JobNote['workplace_rating']>): ReactNode {
  const by =
    given_by === null ? '' : `, by ${given_by === 1 ? '1 person' : `${grouped(given_by)} people`}`
  const where = whose ?? (url !== null && 'this page')
  return (
    <>
      {`Rated ${grouped(score)} out of ${HIGHEST_WORKPLACE_RATING} as a place to work${by}`}
      {where !== false && <>, on {url === null ? where : <WebLink to={url}>{where}</WebLink>}</>}
    </>
  )
}

function formLines({
  written_answers,
  long_answers,
  read_on,
}: NonNullable<JobNote['application_form']>): (string | false)[] {
  const asksFor = 'The application form asks for'
  const long = long_answers === 0 ? 'none' : long_answers
  return [
    written_answers !== null &&
      `${asksFor} ${counted(written_answers, 'written answer')}${long === null ? '' : `, ${long} of them long`}`,
    written_answers === null &&
      long_answers !== null &&
      `${asksFor} ${counted(long_answers, 'long answer')}`,
    read_on !== null && `You read the application form on ${dayText(read_on)}`,
  ]
}

function counted(count: number, what: string): string {
  return `${grouped(count)} ${what}${count === 1 ? '' : 's'}`
}
