import { afterEach, describe, expect, it, vi } from 'vitest'
import { signedIn, TOKEN } from '../test/signedIn.ts'
import {
  resumeAnswer,
  resumeOfJobWith,
  stubResumeService,
  writtenResumeWith,
} from '../test/resumeAnswers.ts'
import { thrownAway } from '../test/writingService.ts'
import {
  type ResumeOfJob,
  fetchTailoredResume,
  saveTailoredResumeEdit,
  throwTailoredResumeAway,
  writeTailoredResume,
} from './tailoredResumes.ts'

const NOT_RATED = 'This job is no longer among those rated for you.'
const SHOWN = writtenResumeWith({ id: 21, edits: 2 })
const NOT_SAVED =
  'This resume was changed, written again or thrown away since this page read it, so nothing was saved.'

describe('the routes of a tailored resume', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('reads the resume of the job with the token, and gives it as the service does', async () => {
    const body = resumeOfJobWith({ resume: writtenResumeWith({ edited: 'Mine', edits: 1 }) })
    const service = stubResumeService({ read: [() => resumeAnswer(200, body)] })

    expect(await fetchTailoredResume(signedIn, 7)).toEqual({ stands: body })
    expect(service.asked).toEqual(['GET 7/resume'])
    expect([...service.tokens]).toEqual([`Bearer ${TOKEN}`])
  })

  const line = { text: 'Ran it.', rests_on: [1], own_words: false }
  it.each([
    ['a line that names one that is not there', { sections: [{ heading: 'Experience', lines: [{ ...line, rests_on: [7] }] }] }],
    ['a line that names none', { sections: [{ heading: 'Experience', lines: [{ ...line, rests_on: [] }] }] }],
    ['a line of which it is not known whose words it is', { sections: [{ heading: 'Experience', lines: [{ text: 'Ran it.', rests_on: [1] }] }] }],
    ['a contact line that is not there', { contact: [7] }],
    ['a section with no heading', { sections: [{ lines: [line] }] }],
    ['a count that is none', { replaced: null }],
    ['a text of theirs that is none', { edited: 7 }],
    ['a number of changes that is none', { edits: -1 }],
    ['one of no day', { resume_read_at: 'yesterday' }],
  ])('says that the page is too old for %s', async (_what, fields) => {
    const resume = { ...writtenResumeWith(), ...fields }
    const body = { ...resumeOfJobWith(), resume } as ResumeOfJob
    stubResumeService({ read: [() => resumeAnswer(200, body)] })

    expect(await fetchTailoredResume(signedIn, 7)).toBe('page-too-old')
  })

  it('asks for the first with no resume named, and for the next with the one that is shown', async () => {
    const body = resumeOfJobWith({ running: true, last_asked: 22, left: 9 })
    const service = stubResumeService({ write: [() => resumeAnswer(202, body)] })

    expect(await writeTailoredResume(signedIn, 7, null)).toEqual({ stands: body })
    expect(service.sent).toEqual([])
    await writeTailoredResume(signedIn, 7, SHOWN)

    expect(service.asked).toEqual(['POST 7/resume', 'POST 7/resume'])
    expect(service.sent).toEqual([{ resume: 21, edits: 2 }])
  })

  it.each([
    ['their text', 'Mara Quill\n\nCranes'],
    ['nothing, to go back to what was written', null],
  ])('saves %s for the resume that is shown', async (_what, text) => {
    const body = resumeOfJobWith({ resume: writtenResumeWith({ edited: text, edits: 3 }) })
    const service = stubResumeService({ save: [() => resumeAnswer(200, body)] })

    expect(await saveTailoredResumeEdit(signedIn, 7, SHOWN, text)).toEqual({ stands: body })
    expect(service.asked).toEqual(['PUT 7/resume/text'])
    expect(service.sent).toEqual([{ resume: 21, edits: 2, text }])
  })

  it.each([
    [409, NOT_SAVED, NOT_SAVED],
    [
      422,
      [{ type: 'resume_text_too_long', loc: ['body', 'text'], msg: 'The resume text can be at most 15,000 characters' }],
      'The resume text can be at most 15,000 characters.',
    ],
  ])('says why a text was refused with a %i', async (status, detail, message) => {
    stubResumeService({ save: [() => resumeAnswer(status, { detail })] })

    expect(await saveTailoredResumeEdit(signedIn, 7, SHOWN, 'x')).toEqual({ refused: message })
  })

  it('says of a job that is not rated any longer that it is not', async () => {
    stubResumeService({ read: [() => resumeAnswer(404, { detail: 'no such lead' })] })

    expect(await fetchTailoredResume(signedIn, 7)).toEqual({ refused: NOT_RATED })
  })

  it('throws away the resume that it names, as often changed as it was', async () => {
    const service = stubResumeService({ remove: [thrownAway] })

    expect(await throwTailoredResumeAway(signedIn, 7, SHOWN)).toBe('thrown-away')
    expect(service.asked).toEqual(['DELETE 7/resume?resume=21&edits=2'])
  })
})
