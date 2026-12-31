import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { LETTER } from '../test/jobDocuments.ts'
import { FULL_NOTE } from '../test/jobNotes.ts'
import { markWith } from '../test/markAnswers.ts'
import { answerOnlyAbort, stubFetch } from '../test/requests.ts'
import { writtenResumeWith } from '../test/resumeAnswers.ts'
import { signedIn } from '../test/signedIn.ts'
import { changeUpdates } from './applicationUpdates.ts'
import * as briefs from './briefs.ts'
import * as filters from './filters.ts'
import { fetchHealth } from './health.ts'
import * as interview from './interview.ts'
import * as jobDocuments from './jobDocuments.ts'
import { readJobNote, writeJobNote } from './jobNotes.ts'
import { EVERY_LEAD, readLeads } from './leads.ts'
import * as leadWeights from './leadWeights.ts'
import * as links from './links.ts'
import * as marks from './marks.ts'
import { fetchMe } from './me.ts'
import * as modelKey from './modelKey.ts'
import { readModelProviders } from './modelProviders.ts'
import { deleteMyData } from './myData.ts'
import * as ownJobs from './ownJobs.ts'
import * as profile from './profile.ts'
import * as questions from './questions.ts'
import type { GetToken } from './request.ts'
import * as resume from './resume.ts'
import * as resumeText from './resumeText.ts'
import { readStanding } from './standing.ts'
import { starLead } from './stars.ts'
import * as tailoredResumes from './tailoredResumes.ts'
import { fetchUsage } from './usage.ts'

type Ask = (getToken: GetToken, signal: AbortSignal) => Promise<unknown>
type Client = { ask: Ask; changes: boolean; limitMs: number }

const reads = (ask: Ask, limitMs = 5_000): Client => ({ ask, changes: false, limitMs })
const changes = (ask: Ask, limitMs = 5_000): Client => ({ ask, changes: true, limitMs })

const POSTING = 7
const SHOWN = writtenResumeWith()
const WEIGHTS = { fit: 50, newness: 0, pay: 40, place: 10 }

// Every function that asks the service as the signed-in person, by its module and its
// name.
const CLIENTS: Record<string, Client> = {
  'applicationUpdates changeUpdates': changes((token, signal) =>
    changeUpdates(token, POSTING, { do: 'remove', id: 3 }, signal),
  ),
  'briefs fetchBrief': reads((token, signal) => briefs.fetchBrief(token, POSTING, signal)),
  'briefs writeBrief': changes((token, signal) => briefs.writeBrief(token, POSTING, signal)),
  'briefs throwBriefAway': changes((token, signal) =>
    briefs.throwBriefAway(token, POSTING, 12, signal),
  ),
  'filters fetchFilterWords': reads(filters.fetchFilterWords),
  'filters saveFilterWords': changes((token, signal) =>
    filters.saveFilterWords(token, ['sales'], signal),
  ),
  'filters previewFilterWords': reads(
    (token, signal) => filters.previewFilterWords(token, ['sales'], signal),
    15_000,
  ),
  'filters fetchDropped': reads(filters.fetchDropped),
  'interview fetchInterview': reads(interview.fetchInterview),
  'interview startInterview': changes(interview.startInterview),
  'interview answerInterview': changes((token, signal) =>
    interview.answerInterview(token, 'Staff engineer', 'a-step', signal),
  ),
  'interview retryInterview': changes(interview.retryInterview),
  'interview deleteInterview': changes(interview.deleteInterview),
  'jobDocuments readJobDocuments': reads(
    (token, signal) => jobDocuments.readJobDocuments(token, POSTING, signal),
    15_000,
  ),
  'jobDocuments addJobDocument': changes(
    (token, signal) => jobDocuments.addJobDocument(token, POSTING, LETTER, signal),
    15_000,
  ),
  'jobDocuments replaceJobDocument': changes(
    (token, signal) => jobDocuments.replaceJobDocument(token, POSTING, 3, LETTER, signal),
    15_000,
  ),
  'jobDocuments removeJobDocument': changes((token, signal) =>
    jobDocuments.removeJobDocument(token, POSTING, 3, signal),
  ),
  'jobNotes readJobNote': reads((token, signal) => readJobNote(token, POSTING, signal)),
  'jobNotes writeJobNote': changes((token, signal) =>
    writeJobNote(token, POSTING, FULL_NOTE, signal),
  ),
  'leadWeights fetchLeadWeights': reads(leadWeights.fetchLeadWeights),
  'leadWeights saveLeadWeights': changes((token, signal) =>
    leadWeights.saveLeadWeights(token, WEIGHTS, signal),
  ),
  'leads readLeads': reads(
    (token, signal) => readLeads(token, EVERY_LEAD, 0, signal),
    15_000,
  ),
  'links readLinks': reads(links.readLinks),
  'links addLink': changes((token, signal) =>
    links.addLink(token, 'https://jobs.example.com/1001', signal),
  ),
  'links removeLink': changes((token, signal) => links.removeLink(token, 7, signal)),
  'marks readMarks': reads(
    (token, signal) => marks.readMarks(token, 'applied', 0, signal),
    15_000,
  ),
  'marks markLead': changes((token, signal) =>
    marks.markLead(token, POSTING, { kind: 'applied' }, signal),
  ),
  'marks undoMark': changes((token, signal) => marks.undoMark(token, markWith(), signal)),
  'me fetchMe': reads(fetchMe),
  'modelKey readModelKey': reads(modelKey.readModelKey),
  'modelKey saveModelKey': changes(
    (token, signal) => modelKey.saveModelKey(token, 'anthropic', 'sk-placeholder', signal),
    30_000,
  ),
  'modelKey removeModelKey': changes((token, signal) =>
    modelKey.removeModelKey(token, { checked_at: '2026-11-07T12:00:00Z' }, signal),
  ),
  'modelProviders readModelProviders': reads(readModelProviders),
  'myData deleteMyData': changes(deleteMyData, 15_000),
  'ownJobs readOwnJobs': reads(
    (token, signal) => ownJobs.readOwnJobs(token, 0, signal),
    15_000,
  ),
  'ownJobs readOwnJob': reads((token, signal) => ownJobs.readOwnJob(token, POSTING, signal)),
  'ownJobs addOwnJob': changes((token, signal) =>
    ownJobs.addOwnJob(token, { title: 'Dock builder', company: 'Ottermere' }, signal),
  ),
  'ownJobs correctOwnJob': changes((token, signal) =>
    ownJobs.correctOwnJob(token, POSTING, { closed_on: null }, signal),
  ),
  'ownJobs removeOwnJob': changes((token, signal) =>
    ownJobs.removeOwnJob(token, POSTING, 0, signal),
  ),
  'profile fetchProfile': reads(profile.fetchProfile),
  'profile saveSection': changes((token, signal) =>
    profile.saveSection(token, '/profile/target-titles', { titles: ['Designer'] }, signal),
  ),
  'questions fetchQuestions': reads(questions.fetchQuestions),
  'questions askQuestion': changes((token, signal) =>
    questions.askQuestion(token, 'Which first?', null, signal),
  ),
  'resume fetchResume': reads(resume.fetchResume),
  'resume uploadResume': changes(
    (token, signal) => resume.uploadResume(token, new Blob(['%PDF-1.7\n']), signal),
    105_000,
  ),
  'resume removeResume': changes(resume.removeResume),
  'resumeText fetchResumeText': reads(resumeText.fetchResumeText),
  'resumeText saveResumeText': changes((token, signal) =>
    resumeText.saveResumeText(token, 'Avery Example', '2026-11-07T20:29:59Z', signal),
  ),
  'standing readStanding': reads((token, signal) => readStanding(token, POSTING, signal)),
  'stars starLead': changes((token, signal) => starLead(token, POSTING, true, signal)),
  'tailoredResumes fetchTailoredResume': reads((token, signal) =>
    tailoredResumes.fetchTailoredResume(token, POSTING, signal),
  ),
  'tailoredResumes writeTailoredResume': changes((token, signal) =>
    tailoredResumes.writeTailoredResume(token, POSTING, SHOWN, signal),
  ),
  'tailoredResumes saveTailoredResumeEdit': changes((token, signal) =>
    tailoredResumes.saveTailoredResumeEdit(token, POSTING, SHOWN, 'Mine', signal),
  ),
  'tailoredResumes throwTailoredResumeAway': changes((token, signal) =>
    tailoredResumes.throwTailoredResumeAway(token, POSTING, SHOWN, signal),
  ),
  'usage fetchUsage': reads(fetchUsage),
}

// Its route is the one that anybody may ask, so it takes no token.
const HEALTH = reads((_token, signal) => fetchHealth(signal))

const modules = import.meta.glob<string>(
  ['./*.ts', '!./*.test.ts', '!./request.ts', '!./schema.ts'],
  { query: '?raw', import: 'default', eager: true },
)
// The clients of what is written about a job ask through these two, so theirs hold them
// to the same.
const SHARED = ['writings askHowItStands', 'writings askToThrowAway']
const TAKES_A_TOKEN = /^export function (\w+)(?:<.*>)?\(\n? *getToken: GetToken/gm

const signal = () => new AbortController().signal

beforeEach(() => {
  vi.useFakeTimers()
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

it('names every function of this folder that takes a token', () => {
  const found = Object.entries(modules).flatMap(([path, source]) =>
    [...source.matchAll(TAKES_A_TOKEN)].map(
      ([, name]) => `${path.slice('./'.length, -'.ts'.length)} ${name}`,
    ),
  )

  expect(found.filter((name) => !SHARED.includes(name)).sort()).toEqual(
    Object.keys(CLIENTS).sort(),
  )
})

describe.each(Object.entries(CLIENTS))('%s', (_name, { ask }) => {
  it.each([
    ["the service's own body", '{"detail": "sign-in required"}'],
    ["a page in the service's place", '<html>'],
  ])('says that the sign-in has ended on a 401 with %s', async (_body, body) => {
    stubFetch(() => Promise.resolve(new Response(body, { status: 401 })))

    expect(await ask(signedIn, signal())).toBe('signed-out')
  })

  it('says so without asking when there is no session', async () => {
    const fetchMock = stubFetch((_url, init) => answerOnlyAbort(init))

    expect(await ask(() => Promise.resolve(null), signal())).toBe('signed-out')
    expect(fetchMock).not.toHaveBeenCalled()
  })
})

describe.each(Object.entries({ ...CLIENTS, 'health fetchHealth': HEALTH }))(
  '%s',
  (_name, { ask, changes: isChange, limitMs }) => {
    const noAnswer = isChange ? 'unknown' : 'not-sent'

    it('has no answer when the connection fails', async () => {
      stubFetch(() => Promise.reject(new TypeError('Failed to fetch')))

      expect(await ask(signedIn, signal())).toBe(noAnswer)
    })

    it.skipIf(isChange)('says that the page is too old for a body it cannot read', async () => {
      stubFetch(() => Promise.resolve(new Response('{"shape": "a newer one"}', { status: 200 })))

      expect(await ask(signedIn, signal())).toBe('page-too-old')
    })

    it('waits for as long as its route may need, and no longer', async () => {
      stubFetch((_url, init) => answerOnlyAbort(init))
      const ended = vi.fn()
      void ask(signedIn, signal()).then(ended)

      await vi.advanceTimersByTimeAsync(limitMs - 1)
      expect(ended).not.toHaveBeenCalled()
      await vi.advanceTimersByTimeAsync(1)

      expect(ended).toHaveBeenCalledExactlyOnceWith(noAnswer)
    })

    it('ends when its caller gives it up, and cancels what it asked', async () => {
      const fetchMock = stubFetch((_url, init) => answerOnlyAbort(init))
      const caller = new AbortController()
      const asked = ask(signedIn, caller.signal)
      await vi.advanceTimersByTimeAsync(0)

      caller.abort()

      expect(await asked).toBe('aborted')
      expect(fetchMock.mock.calls[0]?.[1]?.signal?.aborted).toBe(true)
    })
  },
)
