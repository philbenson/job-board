import { describe, expect, it } from 'vitest'
import { writtenResumeWith } from '../../test/resumeAnswers.ts'
import { dayOfMoment } from '../wording/dayText.ts'
import { notKept, resumeAsText, writtenFromResume } from './tailoredText.ts'

describe('what the page says of a tailored resume', () => {
  it('says which text it was written from, and that this has changed since if it has', () => {
    const on = dayOfMoment(writtenResumeWith().resume_read_at)
    const from = `Written by a model from the text of your resume as it was on ${on}, and it may be wrong.`

    expect(writtenFromResume(writtenResumeWith())).toBe(from)
    expect(writtenFromResume(writtenResumeWith({ changed: true }))).toBe(
      `${from} That text has been changed or removed since then, and this was not written again.`,
    )
  })

  it('says first of a text of their own that it is theirs, and then what they began from', () => {
    const on = dayOfMoment(writtenResumeWith().resume_read_at)
    const from = `This is your own text. Nothing checks it against your resume. You began from what a model wrote from the text of your resume as it was on ${on}.`
    const look = 'Read each line against your own before you send it. Look for a degree, a job title or an employer you never had.'

    expect(writtenFromResume(writtenResumeWith({ edited: 'Mine' }))).toBe(`${from} ${look}`)
    expect(writtenFromResume(writtenResumeWith({ edited: 'Mine', changed: true }))).toBe(
      `${from} The text of your resume has been changed or removed since then. ${look}`,
    )
  })

  it('counts what was not kept as it was written, each by what was done, and says nothing of none', () => {
    const none = { replaced: 0, left_out: 0, headings_replaced: 0 }

    expect(notKept(writtenResumeWith(none))).toEqual([])
    expect(notKept(writtenResumeWith({ ...none, replaced: 1 }))).toEqual([
      '1 line did not pass the check, so your own words are shown instead, and are marked.',
    ])
    expect(notKept(writtenResumeWith({ ...none, left_out: 1 }))).toEqual([
      '1 thing was left out: it named no line of your resume, held nothing, or went past the most that is kept.',
    ])
    expect(notKept(writtenResumeWith({ replaced: 3, left_out: 2, headings_replaced: 1 }))).toEqual([
      '3 lines did not pass the check, so your own words are shown instead, and are marked.',
      '2 things were left out: each named no line of your resume, held nothing, or went past the most that is kept.',
      '1 heading was neither yours nor a common one, and was replaced by “Other”.',
    ])
  })

  it('is copied as the person changed it, and as it was written until they do', () => {
    expect(resumeAsText(writtenResumeWith())).toBe(writtenResumeWith().text)
    expect(resumeAsText(writtenResumeWith({ edited: 'Mine' }))).toBe('Mine')
  })
})
