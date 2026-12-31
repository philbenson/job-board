import type { JobNote } from '../api/jobNotes.ts'

const NOTHING: JobNote = {
  note: null,
  own_fit: null,
  still_weighing: null,
  pay_to_ask: null,
  pay_asked: null,
  posted_pay_low: null,
  posted_pay_high: null,
  office_days: null,
  must_move: null,
  agency: null,
  technologies: null,
  workplace_rating: null,
  application_form: null,
  further_links: null,
}

/** What a person keeps beside a job: nothing but what `fields` says. */
export function jobNoteWith(fields: Partial<JobNote> = {}): JobNote {
  return { ...NOTHING, ...fields }
}

/** One in which every part is filled. */
export const FULL_NOTE = jobNoteWith({
  note: 'Met the crew.\n\nThe pier is due for repair.',
  own_fit: 4,
  still_weighing: 'The commute.',
  pay_to_ask: 210_000,
  pay_asked: 205_000,
  posted_pay_low: 180_000,
  posted_pay_high: 220_000,
  office_days: 3,
  must_move: true,
  agency: 'Quayside Example',
  technologies: 'Go, PostgreSQL',
  workplace_rating: {
    score: 4.1,
    given_by: 1_234,
    whose: 'Example Ratings',
    url: 'https://ratings.example.com/ottermere',
  },
  application_form: {
    questions: ['Why this harbour?', 'What did you last repair?'],
    written_answers: 3,
    long_answers: 2,
    read_on: '2026-12-18',
  },
  further_links: [{ name: 'The harbour plan', url: 'https://example.com/plan' }],
})
