import { useAuth } from '@clerk/react'
import { useCallback, useEffect, useId, useRef, useState } from 'react'
import {
  answerInterview,
  deleteInterview,
  fetchInterview,
  retryInterview,
  startInterview,
  type FailureCode,
  type InterviewBody,
  type MissingItem,
} from '../../api/interview.ts'
import type { ModelProvider } from '../../api/modelProviders.ts'
import { failed, isFinal, type NoAnswer, type Refused, whyNot } from '../../api/request.ts'
import { focusHere } from '../controls/focusHere.ts'
import { asStored } from '../controls/storedText.ts'
import { PartHeading } from '../panel/PartHeading.tsx'
import { PAGE_PARTS } from '../panel/partsOfThePage.ts'
import { LOST_TOUCH, usePoll } from '../panel/usePoll.ts'
import { failureSentence } from '../wording/interviewFailures.ts'
import { RATING_STARTS } from '../wording/ratingStarts.ts'
import { AnswerBox } from './AnswerBox.tsx'
import { Conversation } from './Conversation.tsx'

const LOADING = 'Loading your interview…'
const NOT_LOADED = 'Could not load your interview.'
const TAKING_TURN = 'The interviewer is taking its turn…'
const REPLIED = 'The interviewer replied.'
const ENDED = 'The interview has ended.'
const NOT_STARTED = 'Could not start the interview. Try again.'
const START_UNSURE =
  'Could not tell whether the interview started. Try again: it is safe to press twice.'
const NOT_SENT = 'Could not send your answer. Try again.'
const SEND_UNSURE =
  'Could not tell whether your answer was sent. Send it again: it is safe to press twice.'
const GONE_ON = 'Your answer was not sent, and the interview has gone on since.'
const NOT_RETRIED = 'Could not try the turn again. Try again.'
const RETRY_UNSURE = 'Could not tell whether the turn was tried again. Try again.'
const NOT_DELETED = 'Could not delete the conversation. Try again.'
const DELETE_UNSURE =
  'Could not tell whether the conversation was deleted. Try again: it is safe to press twice.'
const CONFIRM = 'Delete this conversation? Your profile keeps what the interview saved.'
const NO_INTERVIEW = 'No interview started.'
const KEPT = 'Your profile holds what it saved, and you can edit it at any time.'

const INTRODUCTION =
  'The interviewer reads your resume’s text, asks you one question at a time, and saves what it learns into your profile beside it.'

const MISSING_LINES: Record<MissingItem, string> = {
  'working-key': 'Save a working key above first',
  'checked-resume-text': 'Check your resume’s text above first',
}

// What the status line says while a request the person made is out.
type Busy = 'starting' | 'answering' | 'retrying' | 'deleting'

const BUSY_LINES: Record<Busy, string> = {
  starting: 'Starting the interview…',
  answering: 'Sending your answer…',
  retrying: 'Trying the turn again…',
  deleting: 'Deleting the conversation…',
}

type Shown =
  | { kind: 'loading' }
  | { kind: 'unreadable'; why: NoAnswer }
  | { kind: 'interview'; interview: InterviewBody }

// An answer the person sent, and how many entries the interview held then; the
// answer itself comes after those.
type Sent = { text: string; after: number }

// One that no answer of the service's says was taken. `refused` where the service
// refused it, which it also does where the same answer, sent before, was taken.
type Unsure = Sent & { refused: boolean }

// What a request's answer leaves to read: the interview it refused or found
// gone, which is not the one shown; nothing, when the answer brings the
// interview or a read sent after it; or only a change that came meanwhile.
type Then = 'read' | 'covered' | 'read if changed'

// Where focus goes once the next render has put it on the page: a control,
// the heading, or the heading only if what held focus has left the page. It
// goes nowhere once the person has moved it out of the panel.
type FocusTarget = 'heading' | 'heading if lost' | 'delete' | 'keep'

/**
 * The onboarding interview: before a start, what it does and what it still
 * needs; once started, the conversation so far, the box to answer the
 * question it waits on, how many model calls it has used, and how it ended.
 *
 * It reads the interview on mount, and again as `usePoll` does while a turn
 * runs. Where it could not load, Retry reads it again. Every conflict and every
 * "no interview" reads it again, the backend's sentence staying in the alert
 * line. After a refused answer or a request that was never sent it is read only
 * if a change came while the request was out.
 *
 * A request that had no answer may have been taken, so the panel reads the
 * interview before it says anything of it, and goes on as for an answer where it
 * was. An answer was taken only if the conversation holds it: the question may
 * have been answered from another page, and a turn that runs may be that one's.
 * The same is asked of an answer that was refused, since the refusal may be that
 * of a second press after a first that was taken.
 *
 * The status and alert lines stay on the page, empty when there is nothing to
 * say, so a screen reader hears each change of their words. While a request
 * runs its controls are held with aria-disabled rather than disabled, which
 * would drop keyboard focus to the page, and their handlers do nothing. A
 * control that leaves the page with focus on it hands focus to the heading.
 */
export function InterviewPanel({
  changes = 0,
  provider = null,
  onSaved,
  onTurnEnded,
  onRefused = () => {},
}: {
  /**
   * Counts the page's changes to the key and the resume. Each new count reads the
   * interview once more, unless a turn's poll is reading it already. One that
   * comes while a request is out waits for the request's answer, and reads only
   * if the answer brings no read of its own.
   */
  changes?: number
  /**
   * Whose key is saved, or null where none is known. The introduction names it,
   * and `failureSentence` says what a failed turn's sentence may do with it.
   */
  provider?: ModelProvider | null
  /**
   * Called when a read holds more saved entries than the one before it. The first
   * read does not count, since the profile's own load is current.
   */
  onSaved?: () => void
  /** Called once for each turn the poll watched end, with why it failed, or null. */
  onTurnEnded?: (failure: FailureCode | null) => void
  /** Called when the service would not take a start, an answer or a retry as things stand. */
  onRefused?: () => void
}) {
  const { getToken } = useAuth()
  const [shown, setShown] = useState<Shown>({ kind: 'loading' })
  const [busy, setBusy] = useState<Busy | null>(null)
  // Whether the read that Retry asked for is still out.
  const [retryingRead, setRetryingRead] = useState(false)
  // A refusal or failure of the person's last request, until their next one, or
  // until the poll sees a turn end: how that ended is the news then.
  const [problem, setProblem] = useState('')
  const [text, setText] = useState('')
  // The answer the service said it took, shown as said until a read holds it.
  const [sent, setSent] = useState<Sent | null>(null)
  // Whether the answer box stays, held, through the turn an answer started.
  const [boxKept, setBoxKept] = useState(false)
  // What to say while the newest read of a running turn has failed.
  const [lostTouch, setLostTouch] = useState('')
  // How the turn that the poll watched ended, but for one that failed: the
  // alert line says why it did.
  const [news, setNews] = useState('')
  // Whether the delete is asking to be confirmed.
  const [confirming, setConfirming] = useState(false)
  const questionId = useId()
  const section = useRef<HTMLElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const deleteButton = useRef<HTMLButtonElement>(null)
  const keepButton = useRef<HTMLButtonElement>(null)
  const focusNext = useRef<FocusTarget | null>(null)
  // Aborted when the panel goes, so no answer lands on a panel that has gone.
  const lifetime = useRef<AbortController | null>(null)
  // A read the panel asks for once, outside the poll; a newer one aborts it.
  const readOnce = useRef<AbortController | null>(null)
  // Whether a change came while a request was out.
  const changeWaiting = useRef(false)
  // Set until a read tells whether it was taken.
  const unsure = useRef<Unsure | null>(null)
  // How many saved entries the last interview shown held; null before any.
  const savedCount = useRef<number | null>(null)
  // The page's latest callbacks, read when there is something to tell rather
  // than when `show` was made, so `show` stays the same for the panel's life.
  const tellSaved = useRef(onSaved)
  const tellTurnEnded = useRef(onTurnEnded)
  useEffect(() => {
    tellSaved.current = onSaved
    tellTurnEnded.current = onTurnEnded
  })

  useEffect(() => {
    const target = focusNext.current
    if (target === null) {
      return
    }
    focusNext.current = null
    if (!focusHere(section.current)) {
      return
    }
    if (target === 'delete' || target === 'keep') {
      const controls = { delete: deleteButton, keep: keepButton }
      controls[target].current?.focus()
      return
    }
    const lost = !(section.current?.contains(document.activeElement) ?? false)
    if (target === 'heading' || lost) {
      heading.current?.focus()
    }
  })

  // Every interview the backend gives goes through here. `polled` says the
  // read was the poll's, which watched the turn.
  const show = useCallback((interview: InterviewBody, polled: boolean): void => {
    const running = interview.status === 'running'
    // A control holding focus may leave with the new state.
    if (
      focusNext.current === null &&
      (section.current?.contains(document.activeElement) ?? false)
    ) {
      focusNext.current = 'heading if lost'
    }
    const saved = interview.entries.filter((entry) => entry.kind === 'saved').length
    if (savedCount.current !== null && saved > savedCount.current) {
      tellSaved.current?.()
    }
    savedCount.current = saved
    const lost = unsure.current
    const taken = lost !== null && holds(interview, lost)
    // The poll reads only while a turn runs, so this is the read that saw it
    // end, as is one that finds a refused answer taken. What was refused is out
    // of date, so it goes before anything below says what is new.
    const sawEnd = !running && (polled || (taken && lost.refused))
    if (sawEnd) {
      setProblem('')
      tellTurnEnded.current?.(interview.failure)
    }
    // The service puts an answer among the entries before it asks the model (_converse
    // in the backend's interview/runs.py), so a running turn shows it too, but not from
    // its first moment. After a failed turn it may show only once that is tried again.
    // Until it shows, the text stays in the box, and is not shown as said.
    if (taken) {
      unsure.current = null
      // Words typed since a refusal are for the question asked now.
      setText((typed) => (typed === lost.text ? '' : typed))
    } else if (lost !== null && !running && interview.status !== 'failed') {
      unsure.current = null
      // Of a refused answer the service's own sentence says why.
      if (!lost.refused && hasStarted(interview)) {
        setProblem(GONE_ON)
      }
    }
    setShown({ kind: 'interview', interview })
    setLostTouch('')
    setNews(sawEnd ? endOfTurn(interview) : '')
    setBoxKept((kept) => kept && running)
    // A running turn holds the interview, so it cannot be deleted.
    setConfirming((asking) => asking && !running)
    setSent((answer) =>
      answer !== null && running && interview.entries.length <= answer.after ? answer : null,
    )
  }, [])

  // Reads the interview outside the poll: first on mount, then whenever what
  // is shown is out of date. A read that fails leaves the interview shown, as
  // the alert line already says why; only with none shown does it say that the
  // interview could not load.
  const readAgain = useCallback((): void => {
    readOnce.current?.abort()
    const controller = new AbortController()
    readOnce.current = controller
    void fetchInterview(getToken, controller.signal).then((read) => {
      // An aborted read was replaced by a newer one, or belongs to a panel
      // that has gone; see ServiceStatus for why its answer must not be shown.
      if (read === 'aborted') {
        return
      }
      setRetryingRead(false)
      if (failed(read)) {
        setShown((was) => (was.kind === 'interview' ? was : { kind: 'unreadable', why: read }))
      } else {
        show(read.interview, false)
      }
    })
  }, [getToken, show])

  // The latest readAgain, so the panel's lifetime below depends on nothing:
  // were it to end and begin again while a request was out, the request would
  // be aborted, and its handler would return with the panel still held.
  const firstRead = useRef(readAgain)
  useEffect(() => {
    firstRead.current = readAgain
  })

  useEffect(() => {
    const controller = new AbortController()
    lifetime.current = controller
    firstRead.current()
    return () => {
      controller.abort()
      readOnce.current?.abort()
    }
  }, [])

  const running = shown.kind === 'interview' && shown.interview.status === 'running'

  usePoll(running, async (signal) => {
    const got = await fetchInterview(getToken, signal)
    // Replaced by a newer read, or the poll has stopped.
    if (got === 'aborted') {
      return false
    }
    if (failed(got)) {
      setLostTouch(whyNot(got, LOST_TOUCH))
      return !isFinal(got)
    }
    show(got.interview, true)
    return true
  })

  // A request the person makes answers with the interview as it now is, so a
  // read for a change still out would show it as it was: the request drops it
  // as it is sent, and again once its answer is in.
  function dropReadOnce(): void {
    readOnce.current?.abort()
  }

  // Once a request's answer is in, reads again what it leaves out of date. A
  // change that came while it was out reads now, after the request committed,
  // so the backend's answer to the read cannot be older than the request's.
  function settle(then: Then): void {
    dropReadOnce()
    const changed = changeWaiting.current
    changeWaiting.current = false
    if (then === 'read' || (then === 'read if changed' && changed)) {
      readAgain()
    }
  }

  // The page counts changes to the key and the resume, each of which can
  // change what the interview is missing. A running turn's poll is already
  // reading, and its last read is current.
  const seenChanges = useRef(changes)
  useEffect(() => {
    if (changes === seenChanges.current) {
      return
    }
    seenChanges.current = changes
    if (busy !== null) {
      changeWaiting.current = true
    } else if (!running) {
      readAgain()
    }
  }, [changes, busy, running, readAgain])

  // What a request that had no answer came to: the interview there is now, for
  // the request to go on with, where `taken` says that it holds what was asked.
  // The read is sent after the request, so it covers any change so far.
  async function takenAfterAll(
    signal: AbortSignal,
    taken: (now: InterviewBody) => boolean,
    notTaken: string,
    unsure: string,
  ): Promise<{ interview: InterviewBody } | Refused | 'aborted'> {
    settle('covered')
    const now = await fetchInterview(getToken, signal)
    if (now === 'aborted') {
      return now
    }
    if (failed(now)) {
      return { refused: whyNot(now, unsure) }
    }
    if (taken(now.interview)) {
      return now
    }
    show(now.interview, false)
    return { refused: notTaken }
  }

  // The same of a delete, after which there is no interview that has started.
  async function deletedAfterAll(signal: AbortSignal): Promise<'deleted' | Refused | 'aborted'> {
    const gone = (now: InterviewBody): boolean => !hasStarted(now)
    const found = await takenAfterAll(signal, gone, NOT_DELETED, DELETE_UNSURE)
    return typeof found === 'object' && 'interview' in found ? 'deleted' : found
  }

  function retryRead(): void {
    if (!retryingRead) {
      setRetryingRead(true)
      readAgain()
    }
  }

  async function start(): Promise<void> {
    const signal = lifetime.current?.signal
    if (signal === undefined || busy !== null) {
      return
    }
    setBusy('starting')
    dropReadOnce()
    setProblem('')
    setNews('')
    const reply = await startInterview(getToken, signal)
    const started =
      reply === 'unknown'
        ? await takenAfterAll(signal, hasStarted, NOT_STARTED, START_UNSURE)
        : reply
    if (started === 'aborted') {
      return
    }
    setBusy(null)
    if (failed(started)) {
      setProblem(whyNot(started, NOT_STARTED))
      settle('read if changed')
      return
    }
    if ('conflict' in started) {
      setProblem(started.conflict)
      onRefused()
      settle('read')
      return
    }
    // Start leaves the page with the running interview, handing focus to the
    // heading; the poll reads it next.
    settle('covered')
    show(started.interview, reply === 'unknown')
  }

  async function answer(): Promise<void> {
    const signal = lifetime.current?.signal
    // The step of the question on the page, which is the one the text answers.
    const asked = shown.kind === 'interview' ? shown.interview : null
    const step = asked?.step ?? null
    if (signal === undefined || busy !== null || asked === null || step === null) {
      return
    }
    const answered = text
    setBusy('answering')
    unsure.current = null
    dropReadOnce()
    setProblem('')
    setNews('')
    const reply = await answerInterview(getToken, answered, step, signal)
    const outcome =
      reply === 'unknown'
        ? await takenAfterAll(
            signal,
            // By this answer or by one from another page, which `show` tells apart.
            (now) => hasStarted(now) && (now.status === 'running' || now.step !== step),
            NOT_SENT,
            SEND_UNSURE,
          )
        : reply
    if (outcome === 'aborted') {
      return
    }
    setBusy(null)
    if (failed(outcome)) {
      setProblem(whyNot(outcome, NOT_SENT))
      settle('read if changed')
    } else if (outcome === 'no interview') {
      setProblem(NO_INTERVIEW)
      settle('read')
    } else if ('conflict' in outcome) {
      // The text stays in the box for the question the read brings, unless the
      // read holds it: one sent before had no reply, and was taken.
      unsure.current = { text: answered, after: asked.entries.length, refused: true }
      setProblem(outcome.conflict)
      onRefused()
      settle('read')
    } else {
      settle('covered')
      // The box stays, held, through the turn, so focus on it or on Send stays
      // where it is. It empties once the answer is known to be taken.
      setBoxKept(true)
      const lookedUp = reply === 'unknown'
      if (lookedUp) {
        unsure.current = { text: answered, after: asked.entries.length, refused: false }
      } else {
        setText('')
        setSent({ text: answered, after: outcome.interview.entries.length })
      }
      show(outcome.interview, lookedUp)
    }
  }

  async function retry(): Promise<void> {
    const signal = lifetime.current?.signal
    const ended = shown.kind === 'interview' ? shown.interview : null
    if (signal === undefined || busy !== null || ended === null) {
      return
    }
    setBusy('retrying')
    dropReadOnce()
    setProblem('')
    setNews('')
    const reply = await retryInterview(getToken, signal)
    const retried =
      reply === 'unknown'
        ? await takenAfterAll(
            signal,
            (now) => hasStarted(now) && !endedAlike(now, ended),
            // The turn may have been tried and have ended as it did before.
            RETRY_UNSURE,
            RETRY_UNSURE,
          )
        : reply
    if (retried === 'aborted') {
      return
    }
    setBusy(null)
    if (failed(retried)) {
      setProblem(whyNot(retried, NOT_RETRIED))
      settle('read if changed')
    } else if (retried === 'no interview') {
      setProblem(NO_INTERVIEW)
      settle('read')
    } else if ('conflict' in retried) {
      setProblem(retried.conflict)
      onRefused()
      settle('read')
    } else {
      // Try again leaves the page with the running interview, handing focus to
      // the heading; the poll reads it next.
      settle('covered')
      show(retried.interview, reply === 'unknown')
    }
  }

  async function remove(): Promise<void> {
    const signal = lifetime.current?.signal
    if (signal === undefined || busy !== null) {
      return
    }
    setBusy('deleting')
    dropReadOnce()
    setProblem('')
    setNews('')
    const reply = await deleteInterview(getToken, signal)
    const removed = reply === 'unknown' ? await deletedAfterAll(signal) : reply
    if (removed === 'aborted') {
      return
    }
    if (removed !== 'deleted') {
      setBusy(null)
      if (failed(removed)) {
        // The question stays open, with focus on Delete it, to ask again.
        setProblem(whyNot(removed, NOT_DELETED))
        settle('read if changed')
        return
      }
      setConfirming(false)
      if (removed === 'no interview') {
        // Delete it leaves the page with the confirm step, and the read for
        // the interview is still out.
        focusNext.current = 'heading'
        setProblem(NO_INTERVIEW)
      } else {
        focusNext.current = 'delete'
        setProblem(removed.conflict)
      }
      settle('read')
      return
    }
    // The read below is sent after the delete, so it covers any change so far.
    settle('covered')
    // The 204 carries no body, and what a start still needs is only the
    // backend's to say, so the panel reads the interview, not-started now.
    const read = await fetchInterview(getToken, signal)
    if (read === 'aborted') {
      return
    }
    setBusy(null)
    setConfirming(false)
    setText('')
    settle('read if changed')
    // Not Start, which Enter pressed again would press: a start spends the person's key.
    focusNext.current = 'heading'
    if (failed(read)) {
      setShown({ kind: 'unreadable', why: read })
      return
    }
    show(read.interview, false)
  }

  const interview = shown.kind === 'interview' ? shown.interview : null
  const status = interview?.status ?? null

  let statusLine = ''
  if (busy !== null) {
    statusLine = BUSY_LINES[busy]
  } else if (shown.kind === 'loading' || retryingRead) {
    statusLine = LOADING
  } else if (status === 'running') {
    statusLine = lostTouch || TAKING_TURN
  } else {
    statusLine = news
  }

  let alertLine = problem
  if (alertLine === '' && shown.kind === 'unreadable' && !retryingRead) {
    alertLine = whyNot(shown.why, NOT_LOADED)
  } else if (alertLine === '' && interview?.status === 'failed') {
    // The backend names a failed turn's cause; without one, it is its own.
    alertLine = failureSentence(interview.failure ?? 'unexpected', provider)
  }

  const boxShown = status === 'waiting' || (status === 'running' && boxKept)

  return (
    <section ref={section} aria-labelledby={PAGE_PARTS.interview.id}>
      <PartHeading part={PAGE_PARTS.interview} ref={heading} />
      <p role="status">{statusLine}</p>
      {interview?.status === 'not-started' &&
        (interview.missing.length === 0 ? (
          <>
            <p>
              {INTRODUCTION} It runs on your own {provider === null ? '' : `${provider.name} `}key.{' '}
              {RATING_STARTS}
            </p>
            <button
              type="button"
              aria-disabled={busy !== null}
              onClick={() => {
                void start()
              }}
            >
              Start the interview
            </button>
          </>
        ) : (
          <ul aria-label="Before the interview">
            {interview.missing.map((item) => (
              <li key={item}>{MISSING_LINES[item]}</li>
            ))}
          </ul>
        ))}
      {interview !== null && interview.status !== 'not-started' && (
        <>
          <Conversation
            entries={interview.entries}
            sent={sent?.text ?? null}
            questionId={questionId}
          />
          {interview.status === 'finished' && <p>{`The interview is finished. ${KEPT}`}</p>}
          {interview.status === 'stopped' && (
            <p>{`The interview reached its limit of ${interview.model_call_limit} model calls. ${KEPT}`}</p>
          )}
        </>
      )}
      {boxShown && (
        <AnswerBox
          text={text}
          onText={setText}
          held={busy !== null || status !== 'waiting'}
          questionId={interview?.question == null ? null : questionId}
          onSend={() => {
            void answer()
          }}
        />
      )}
      <p role="alert">{alertLine}</p>
      {shown.kind === 'unreadable' && (
        <button type="button" aria-disabled={retryingRead} onClick={retryRead}>
          Retry <span className="visually-hidden">interview</span>
        </button>
      )}
      {status === 'failed' && (
        <button
          type="button"
          aria-disabled={busy !== null}
          onClick={() => {
            void retry()
          }}
        >
          Try again
        </button>
      )}
      {interview !== null && interview.status !== 'not-started' && (
        <p>{`${interview.model_calls} of ${interview.model_call_limit} model calls used`}</p>
      )}
      {interview !== null &&
        interview.status !== 'not-started' &&
        interview.status !== 'running' &&
        (confirming ? (
          <div>
            <p>{CONFIRM}</p>
            <button
              type="button"
              aria-disabled={busy !== null}
              onClick={() => {
                void remove()
              }}
            >
              Delete it
            </button>{' '}
            <button
              ref={keepButton}
              type="button"
              aria-disabled={busy !== null}
              onClick={() => {
                if (busy === null) {
                  focusNext.current = 'delete'
                  setConfirming(false)
                }
              }}
            >
              Keep it
            </button>
          </div>
        ) : (
          <button
            ref={deleteButton}
            type="button"
            aria-disabled={busy !== null}
            onClick={() => {
              if (busy === null) {
                focusNext.current = 'keep'
                setProblem('')
                setConfirming(true)
              }
            }}
          >
            Delete the conversation
          </button>
        ))}
    </section>
  )
}

function endOfTurn({ status }: InterviewBody): string {
  if (status === 'waiting') {
    return REPLIED
  }
  return status === 'finished' || status === 'stopped' ? ENDED : ''
}

function hasStarted(interview: InterviewBody): boolean {
  return interview.status !== 'not-started'
}

// Whether the person said this since: the same words in an older entry are another answer.
function holds(now: InterviewBody, answer: Sent): boolean {
  const stored = asStored(answer.text)
  return now.entries
    .slice(answer.after)
    .some((entry) => entry.kind === 'person' && entry.text === stored)
}

// Whether an interview whose turn had failed is as it was then.
function endedAlike(now: InterviewBody, then: InterviewBody): boolean {
  return (
    now.status === then.status &&
    now.failure === then.failure &&
    now.model_calls === then.model_calls &&
    now.entries.length === then.entries.length
  )
}
