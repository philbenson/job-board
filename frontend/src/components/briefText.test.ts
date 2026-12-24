import { describe, expect, it } from 'vitest'
import { writtenBriefWith } from '../test/briefAnswers.ts'
import { briefAsText, briefParts, droppedText } from './briefText.ts'
import { dateText } from './dateText.ts'

const READ_AT = '2026-12-24T15:00:00.123456Z'
const JOB = 'Harbour Engineer, Ottermere Example, Remote'

describe('a brief as text', () => {
  it('names the job, says what it was written from, and gives each part with the words a fit rests on', () => {
    const brief = writtenBriefWith({
      fits: [
        { asked: 'Go in production.', have: 'You ran services in Go.', words: 'Eight years of Go', found_in: 'resume' },
        { asked: 'Remote work', have: 'You want it.', words: 'Remote only', found_in: 'profile' },
      ],
    })

    expect(briefAsText(JOB, brief)).toBe(
      [
        JOB,
        '',
        `Written from the posting alone, as it read on ${dateText(READ_AT)}, by a model, and it may be wrong.`,
        '',
        'What the job is',
        '- You would keep the harbour cranes running.',
        '',
        'Where you fit',
        'Each line gives the words it rests on. That they are in your resume or your profile was checked. That they mean what the line says was not.',
        '- Go in production: You ran services in Go. (Your resume says: “Eight years of Go”)',
        '- Remote work: You want it. (Your profile says: “Remote only”)',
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
    expect(text).toContain('\n2 fits were left out: ')
  })

  it('leaves out a part with nothing in it, but says that it found no fit or no gap', () => {
    const empty = { job: [], fits: [], gaps: [], questions: [], not_said: [] }

    expect(briefParts(writtenBriefWith(empty))).toEqual([
      { heading: 'Where you fit', notes: ['It gave none.'], lines: [] },
      { heading: 'Gaps, and how to speak of them', notes: ['It gave none.'], lines: [] },
    ])
    expect(briefParts(writtenBriefWith({ ...empty, dropped: 1 }))[0]?.notes).toEqual([
      droppedText(1),
    ])
  })

  it.each([
    [0, null],
    [1, '1 fit was left out: the words it quoted are in neither your resume nor your profile.'],
    [3, '3 fits were left out: the words they quoted are in neither your resume nor your profile.'],
  ])('says of %i fits left out what became of them', (dropped, said) => {
    expect(droppedText(dropped)).toBe(said)
  })
})
