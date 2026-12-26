import type { ResumeOfJob, WrittenResume } from '../api/tailoredResumes.ts'
import type { Reply } from './requests.ts'
import { type Others, type Stands, stubWritingRoutes } from './writingService.ts'

/** No resume tailored for the job yet, with any field replaced. One it is given is the last asked for. */
export function resumeOfJobWith(fields: Stands<ResumeOfJob> = {}): ResumeOfJob {
  return {
    resume: null,
    running: false,
    last_asked: fields.resume?.id ?? null,
    failure: null,
    left: 10,
    a_day: 10,
    next_at: null,
    ...fields,
  }
}

/**
 * A resume of two sections, the first with a line in the person's own words,
 * with any field replaced.
 */
export function writtenResumeWith(fields: Partial<WrittenResume> = {}): WrittenResume {
  return {
    id: 21,
    source: [
      'Mara Quill',
      'mara@example.com',
      'Harbour systems, Tidewater Example, 2019 to 2024',
      'Ran the crane scheduler in Go for eight ports.',
      'Cut its night alarms by 40%.',
      'Kept the timetable of the ferries.',
    ],
    contact: [1, 2],
    sections: [
      {
        heading: 'Experience',
        lines: [
          {
            text: 'Ran a crane scheduler in Go for eight ports, and cut its night alarms by 40%.',
            rests_on: [4, 5],
            own_words: false,
          },
          { text: 'Kept the timetable of the ferries.', rests_on: [6], own_words: true },
        ],
      },
      {
        heading: 'Employers',
        lines: [
          { text: 'Tidewater Example, 2019 to 2024', rests_on: [3], own_words: false },
        ],
      },
    ],
    replaced: 1,
    left_out: 0,
    headings_replaced: 0,
    resume_read_at: '2026-12-24T15:00:00.123456Z',
    changed: false,
    text: 'Mara Quill\nmara@example.com\n\nExperience\nRan a crane scheduler in Go for eight ports, and cut its night alarms by 40%.\nKept the timetable of the ferries.\n\nEmployers\nTidewater Example, 2019 to 2024',
    edited: null,
    edits: 0,
    ...fields,
  }
}

export function resumeAnswer(status: number, body: ResumeOfJob | { detail: unknown }): Promise<Response> {
  return Promise.resolve(Response.json(body, { status }))
}

const RESUME_ROUTE = /^\/api\/leads\/\d+\/resume(\?resume=\d+&edits=\d+|\/text)?$/

/** Stands in for the four routes of a tailored resume, as stubWritingRoutes says. */
export function stubResumeService({
  read = [],
  write = [],
  save = [],
  remove = [],
  others,
}: {
  read?: Reply[]
  write?: Reply[]
  save?: Reply[]
  remove?: Reply[]
  others?: Others
}) {
  return stubWritingRoutes(
    RESUME_ROUTE,
    { GET: read, POST: write, PUT: save, DELETE: remove },
    others,
  )
}
