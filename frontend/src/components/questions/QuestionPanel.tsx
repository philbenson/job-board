import { useAuth } from '@clerk/react'
import { type RefObject, useEffect, useId, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import type { FailureCode } from '../../api/interview.ts'
import type { Lead } from '../../api/leads.ts'
import type { ModelProvider } from '../../api/modelProviders.ts'
import {
  askQuestion,
  fetchQuestions,
  type LastQuestion,
  type NamedLead,
  type QuestionsBody,
} from '../../api/questions.ts'
import { failed, isFinal, type NoAnswer, whyNot } from '../../api/request.ts'
import { MAX_QUESTION_LENGTH } from '../../api/serviceLimits.ts'
import { asStored } from '../controls/storedText.ts'
import { WritingBox } from '../controls/WritingBox.tsx'
import { LeadLink } from '../job/LeadParts.tsx'
import { SourceCredit } from '../job/SourceCredit.tsx'
import { spokenPosting } from '../job/spokenPosting.ts'
import { LeftToday } from '../panel/LeftToday.tsx'
import { PAGE_PARTS } from '../panel/pageParts.ts'
import { PartHeading } from '../panel/PartHeading.tsx'
import { LOST_TOUCH, usePoll } from '../panel/usePoll.ts'
import { failureSentence } from '../wording/modelFailures.ts'
import { sentOnYourKey } from '../wording/providerWords.ts'

const LOADING = 'Loading your last question…'
const NOT_LOADED = 'Could not load your last question.'
const ASKING = 'Sending your question…'
const READING_LEADS = 'Reading your leads…'
const ANSWERED = 'Your question is answered, below.'
const NOT_ASKED = 'Could not ask your question. Try again.'
const NOT_KNOWN =
  'Could not tell whether your question was asked. Press Retry to see your last question before you ask it again.'
const LOOK_BELOW =
  'Could not tell whether your question was asked. Your last question is below: look at it before you ask again.'

/**
 * A box to ask a question about the leads in, and the last question with its answer.
 * `about` is the job the page was asked to ask about, shown above the box until the
 * person takes it off or its question is answered. `onForget` hears of either, by the
 * lead, since another can take its place meanwhile. Until then a button beside it asks
 * the page, by `onBack`, to go back to that job in its list. The page holds `box`, to
 * put focus there when it sets a job. `provider` is whose key is saved.
 *
 * The words stay in the box, and the job above it, until the question asked here is
 * answered, so that one that failed is asked again by pressing Ask.
 *
 * It reads the last question on mount, and again as `usePoll` does while one is being
 * answered. `onEnded` hears of each that a poll, or the answer to asking it, finds
 * ended, with the failure or null, and `onRefused` of each the service would not take.
 *
 * A question refused reads the last one again, since another tab can have asked one. So
 * does one whose reply was lost, before anything is said of it: asked twice, it is paid
 * for twice. Whether that one was asked is told by the last question before it, and by
 * its words, since another tab may have asked one meanwhile. Where the one before was
 * never read, or the words are others, the person is shown what is last now, and left
 * to tell.
 *
 * Retry, for a last question that could not be read, hands focus to the heading as it
 * goes. The status and alert lines stay on the page, for the reason `StatusLine` gives.
 * The box and its button are held while a question is out or being answered. A held
 * control has `aria-disabled`, since `disabled` would drop keyboard focus. That stops
 * no press, so its handler must do nothing too.
 */
export function QuestionPanel({
  box,
  about,
  provider = null,
  onBack,
  onForget,
  onEnded,
  onRefused = () => {},
}: {
  box: RefObject<HTMLTextAreaElement | null>
  provider?: ModelProvider | null
  about: Lead | null
  onBack: () => void
  onForget: (lead: Lead) => void
  onEnded: (failure: FailureCode | null) => void
  onRefused?: () => void
}) {
  const { getToken } = useAuth()
  const [questions, setQuestions] = useState<QuestionsBody | null>(null)
  // How the first read stands, or the one that Retry asks for: out; over, once a read
  // has answered or a question was asked in its place; or why it failed, which puts
  // Retry on the page.
  const [first, setFirst] = useState<'out' | 'over' | NoAnswer>('out')
  // Whether the read that Retry asked for is out.
  const [retrying, setRetrying] = useState(false)
  const [asking, setAsking] = useState(false)
  // Whether the poll watched the last question be answered.
  const [answered, setAnswered] = useState(false)
  // What to say while the newest read of a question being answered has failed.
  const [lostTouch, setLostTouch] = useState('')
  // Why the last press of Ask came to nothing, until the next.
  const [problem, setProblem] = useState('')
  // Whether a question whose reply was lost may have been asked all the same. Only a
  // read that shows the last question clears it. A later press of Ask that comes to
  // nothing does not.
  const mayBeAsked = useRef(false)
  const [text, setText] = useState('')
  const heading = useRef<HTMLHeadingElement>(null)
  const retryButton = useRef<HTMLButtonElement>(null)
  const aboutId = useId()
  // The newest question asked here, by when it was asked, and the job it was about.
  const asked = useRef<{ at: string; about: Lead | null } | null>(null)
  // Aborted when the panel goes, so no answer lands on a panel that has gone.
  const lifetime = useRef<AbortController | null>(null)
  // A read outside the poll; a newer one, or a question, aborts it.
  const readOnce = useRef<AbortController | null>(null)

  function show(now: QuestionsBody): void {
    // The heading stays, so it can take focus now, before Retry goes.
    if (retryButton.current !== null && document.activeElement === retryButton.current) {
      heading.current?.focus()
    }
    mayBeAsked.current = false
    setQuestions(now)
    setFirst('over')
    setLostTouch('')
  }

  /**
   * The words and the job of the last question go once it is answered, if it was asked
   * here: one that another tab asked leaves in the box what was refused meanwhile.
   */
  function sayEnded({ last: ended }: QuestionsBody): void {
    const isAnswered = ended?.answer != null
    setAnswered(isAnswered)
    if (isAnswered && ended.asked_at === asked.current?.at) {
      setText('')
      if (asked.current.about !== null) {
        onForget(asked.current.about)
      }
    }
    // A press of Ask may have been refused because this question was still being
    // answered, and the line then says so.
    setProblem('')
    onEnded(ended?.failure ?? null)
  }

  const readAgain = (): void => {
    readOnce.current?.abort()
    readOnce.current = new AbortController()
    void fetchQuestions(getToken, readOnce.current.signal).then((got) => {
      if (got === 'aborted') {
        return
      }
      setRetrying(false)
      if (failed(got)) {
        setFirst((was) => (was === 'out' ? got : was))
      } else {
        show(got.questions)
      }
    })
  }

  function retry(): void {
    if (!retrying && !asking) {
      setRetrying(true)
      setProblem('')
      setFirst('out')
      readAgain()
    }
  }

  // The latest readAgain, so that the effect below depends on nothing: were it to end
  // and begin again while a question was out, the question would be aborted, and the
  // box stay held.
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

  const last = questions?.last ?? null
  const running = last?.running === true

  usePoll(running, async (signal) => {
    const got = await fetchQuestions(getToken, signal)
    if (got === 'aborted') {
      return false
    }
    if (failed(got)) {
      setLostTouch(whyNot(got, LOST_TOUCH))
      return !isFinal(got)
    }
    show(got.questions)
    if (got.questions.last?.running !== true) {
      sayEnded(got.questions)
    }
    return true
  })

  async function ask(): Promise<void> {
    const signal = lifetime.current?.signal
    if (signal === undefined || asking) {
      return
    }
    // A read still out would show the last question as it was before this one.
    readOnce.current?.abort()
    setRetrying(false)
    setAsking(true)
    setAnswered(false)
    setProblem('')
    const outcome = await askQuestion(getToken, text, about?.posting_id ?? null, signal)
    const now = outcome === 'unknown' ? await fetchQuestions(getToken, signal) : outcome
    if (now === 'aborted') {
      return
    }
    setAsking(false)
    if (failed(now)) {
      mayBeAsked.current ||= outcome === 'unknown'
      if (typeof now === 'object') {
        readAgain()
        onRefused()
      } else {
        // A failure here puts Retry on the page, which NOT_KNOWN tells the person to
        // press.
        setFirst(questions === null || mayBeAsked.current ? now : 'over')
      }
      setProblem(whyNot(now, mayBeAsked.current ? NOT_KNOWN : NOT_ASKED))
      return
    }
    show(now.questions)
    const taken = now.questions.last
    if (
      taken === null ||
      (outcome === 'unknown' && questions !== null && taken.asked_at === questions.last?.asked_at)
    ) {
      setProblem(NOT_ASKED)
      return
    }
    if (outcome === 'unknown' && (questions === null || taken.question !== asStored(text))) {
      setProblem(LOOK_BELOW)
      return
    }
    asked.current = { at: taken.asked_at, about }
    if (!taken.running) {
      // It had ended by the time the answer came, so no poll watches it end.
      sayEnded(now.questions)
    }
  }

  let statusLine = ''
  if (asking) {
    statusLine = ASKING
  } else if (running) {
    statusLine = lostTouch || READING_LEADS
  } else if (first === 'out') {
    statusLine = LOADING
  } else if (answered) {
    statusLine = ANSWERED
  }

  let alertLine = problem
  if (alertLine === '' && first !== 'out' && first !== 'over') {
    alertLine = whyNot(first, NOT_LOADED)
  } else if (alertLine === '' && last?.answer === null && !running && !asking) {
    // Not while the next question is being sent, or this would be heard as the failure
    // of that one. The backend says why a question failed. Where it does not, the fault
    // is the backend's own.
    alertLine = failureSentence(last.failure ?? 'unexpected', provider)
  }

  return (
    <section aria-labelledby={PAGE_PARTS.question.id}>
      <PartHeading part={PAGE_PARTS.question} ref={heading} />
      <p role="status">{statusLine}</p>
      <p>
        Ask which of your leads to apply to first, what a job asks for, or how it
        compares with your profile. Each question starts afresh: it is told
        nothing of the one before.
      </p>
      <p>
        {sentOnYourKey(provider)} your question and what is read to answer it:
        your leads and their postings, your notes beside jobs, your profile, and
        the jobs you marked, with your reasons and updates. The web addresses in
        your notes, reasons and updates that begin with https:// or www. are left
        out. Your resume and the documents you keep beside jobs are not sent.
      </p>
      {about !== null && (
        <p>
          <span id={aboutId}>About {spokenPosting(about)}</span>{' '}
          <button type="button" onClick={onBack}>
            Back to this job
          </button>{' '}
          <button
            type="button"
            onClick={() => {
              // The button goes with the job, so focus goes to the box it was for.
              flushSync(() => {
                onForget(about)
              })
              box.current?.focus()
            }}
          >
            Take this job off
          </button>
        </p>
      )}
      <WritingBox
        ref={box}
        label="Your question"
        cap={MAX_QUESTION_LENGTH}
        rows={3}
        text={text}
        onText={setText}
        held={asking || running}
        aboutId={about === null ? null : aboutId}
        send="Ask"
        onSend={() => {
          void ask()
        }}
      />
      <p role="alert">{alertLine}</p>
      {(retrying || (first !== 'out' && first !== 'over')) && (
        <button
          ref={retryButton}
          type="button"
          aria-disabled={retrying || asking}
          onClick={retry}
        >
          Retry <span className="visually-hidden">question</span>
        </button>
      )}
      {questions !== null && (
        <p>
          <LeftToday left={questions} many="questions" ask="ask" />
        </p>
      )}
      {last !== null && <LastAsked last={last} />}
    </section>
  )
}

function LastAsked({ last: { question, about, answer } }: { last: LastQuestion }) {
  return (
    <>
      <h3>Your last question</h3>
      <p className="said">{question}</p>
      {about !== null && (
        <p>
          About <LeadInWords lead={about} />
        </p>
      )}
      {answer !== null && (
        <>
          <h3>Its answer</h3>
          <p className="said">
            {/* Keyed by place: an answer never changes, and may name a lead twice. */}
            {answer.map((part, place) =>
              'lead' in part ? <LeadInWords key={place} lead={part.lead} /> : part.text,
            )}
          </p>
          <p>
            A model wrote this answer, and it may be wrong: check it against the
            posting. It is kept until you ask your next question.
          </p>
        </>
      )}
    </>
  )
}

function LeadInWords({ lead }: { lead: NamedLead }) {
  return (
    <>
      <LeadLink lead={lead} /> at {lead.company}
      <SourceCredit posting={lead} inline />
    </>
  )
}
