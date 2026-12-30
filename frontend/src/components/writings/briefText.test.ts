import { describe, expect, it } from 'vitest'
import { writtenBriefWith } from '../../test/briefAnswers.ts'
import { dayOfMoment } from '../wording/dayText.ts'
import { briefAsText, briefParts, droppedText } from './briefText.ts'

const READ_AT = '2026-12-24T15:00:00.123456Z'
const JOB = 'Harbour Engineer, Ottermere Example, Remote'

describe('a brief as text', () => {
  it('names the job, says what it was written from, and gives each part with the words a fit rests on', () => {
    const brief = writtenBriefWith({
      fits: [
        { asked: 'Go in production.', have: 'You ran services in Go.', words: 'Eight years of Go', found_in: 'resume' },
        { asked: 'Harbour cranes', have: 'You ran them.', words: 'Crane rigging', found_in: 'profile' },
      ],
    })

    expect(briefAsText(JOB, brief)).toBe(
      [
        JOB,
        '',
        `Written by a model from the posting, your profile and your resume as they read on ${dayOfMoment(READ_AT)}. Nothing was looked up, and it may be wrong.`,
        '',
        'What the job is',
        '- You would keep the harbour cranes running.',
        '',
        'Where you fit',
        'Each line gives the words it rests on. That they were in your resume or among the skills in your profile was checked. That they mean what the line says was not.',
        '- Go in production: You ran services in Go. (Your resume said: “Eight years of Go”)',
        '- Harbour cranes: You ran them. (Your profile said: “Crane rigging”)',
        '',
        'Gaps, and how to speak of them',
        '- Kubernetes: You have not run it, and would learn it here.',
        '',
        'What to ask',
        '- How many people share the night watch?',
        '',
        'What the posting does not say',
        '- What it pays.',
        '',
      ].join('\n'),
    )
  })

  it('says when the posting has changed since, and how many fits were left out', () => {
    const text = briefAsText(JOB, writtenBriefWith({ changed: true, dropped: 2 }))

    expect(text).toContain('it may be wrong. The posting has changed since then.')
    expect(text).toContain('\n2 fits were left out, each because ')
  })

  it('leaves out a part with nothing in it, but says that it names no fit or no gap', () => {
    const empty = { job: [], fits: [], gaps: [], questions: [], not_said: [] }

    expect(briefParts(writtenBriefWith(empty))).toEqual([
      { heading: 'Where you fit', notes: ['This brief names none.'], lines: [] },
      { heading: 'Gaps, and how to speak of them', notes: ['This brief names none.'], lines: [] },
    ])
    expect(briefParts(writtenBriefWith({ ...empty, dropped: 1 }))[0]?.notes).toEqual([
      droppedText(1),
    ])
  })

  it.each([
    [0, null],
    [
      1,
      '1 fit was left out, because the words it quoted were not found in your resume or among the skills in your profile, or because it was too long or lacked a part.',
    ],
    [
      3,
      '3 fits were left out, each because the words it quoted were not found in your resume or among the skills in your profile, or because it was too long or lacked a part.',
    ],
  ])('says of %i fits left out why, claiming no more than what was looked for', (dropped, said) => {
    expect(droppedText(dropped)).toBe(said)
  })
})
