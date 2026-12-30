import type { WrittenBrief } from '../../api/briefs.ts'
import { dayOfMoment } from '../wording/dayText.ts'

/** A part of a brief: what is said of it as a whole, then its lines. */
export type BriefPart = { heading: string; notes: string[]; lines: string[] }

// The service looks for the words, and cannot tell what they mean. Where it did
// not find them it cannot say that they are not there, only that it did not.
const WHAT_WAS_CHECKED =
  'Each line gives the words it rests on. That they were in your resume or among the skills in your profile was checked. That they mean what the line says was not.'

const NONE_GIVEN = 'This brief names none.'

const SAID_IN: Record<WrittenBrief['fits'][number]['found_in'], string> = {
  resume: 'Your resume said',
  profile: 'Your profile said',
}

/**
 * What a brief was written from and when, and that the posting changed since if it
 * has. Whether the profile or the resume has is not known, so a brief speaks of
 * both in the past.
 */
export function writtenFrom({ posting_read_at, changed }: WrittenBrief): string {
  const from = `Written by a model from the posting, your profile and your resume as they read on ${dayOfMoment(posting_read_at)}. Nothing was looked up, and it may be wrong.`
  return changed ? `${from} The posting has changed since then.` : from
}

/** How many fits the service left out and why, or null for none. */
export function droppedText(dropped: number): string | null {
  if (dropped === 0) {
    return null
  }
  const leftOut = dropped === 1 ? '1 fit was left out,' : `${dropped} fits were left out, each`
  return `${leftOut} because the words it quoted were not found in your resume or among the skills in your profile, or because it was too long or lacked a part.`
}

/**
 * A brief in its parts, in the order they are read. One with no lines is left
 * out, but for the fits and the gaps: that there are none is news too.
 */
export function briefParts(brief: WrittenBrief): BriefPart[] {
  const fits = brief.fits.map(
    ({ asked, have, words, found_in }) =>
      `${named(asked)}: ${have} (${SAID_IN[found_in]}: “${words}”)`,
  )
  const gaps = brief.gaps.map(({ asked, say }) => `${named(asked)}: ${say}`)
  const dropped = droppedText(brief.dropped)
  const ofFits = [fits.length > 0 && WHAT_WAS_CHECKED, dropped].filter(
    (note) => typeof note === 'string',
  )
  const other = (heading: string, lines: string[]): BriefPart[] =>
    lines.length === 0 ? [] : [{ heading, notes: [], lines }]
  return [
    ...other('What the job is', brief.job),
    { heading: 'Where you fit', notes: ofFits.length === 0 ? [NONE_GIVEN] : ofFits, lines: fits },
    {
      heading: 'Gaps, and how to speak of them',
      notes: gaps.length === 0 ? [NONE_GIVEN] : [],
      lines: gaps,
    },
    ...other('What to ask', brief.questions),
    ...other('What the posting does not say', brief.not_said),
  ]
}

/** The whole brief about `job` as plain text, to be kept or read somewhere else. */
export function briefAsText(job: string, brief: WrittenBrief): string {
  const parts = briefParts(brief).flatMap(({ heading, notes, lines }) => [
    heading,
    ...notes,
    ...lines.map((line) => `- ${line}`),
    '',
  ])
  return [job, '', writtenFrom(brief), '', ...parts].join('\n')
}

/** What a posting asks for, to be read on from: a model may end it as a sentence. */
function named(asked: string): string {
  return asked.replace(/[.:;]$/, '')
}
