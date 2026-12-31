import { useAuth } from '@clerk/react'
import { useEffect, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import {
  type Correction,
  type ListedOwnJob,
  NO_LONGER_THERE,
  type OwnJobAsSaid,
  readOwnJob,
} from '../../api/ownJobs.ts'
import { failed, whyNot } from '../../api/request.ts'
import { Confirm } from '../controls/Confirm.tsx'
import { focusHere } from '../controls/focusHere.ts'
import type { SaveOutcome } from '../controls/useFormFields.ts'
import type { OnUnsent } from '../controls/useUnsent.ts'
import { jobHeading } from '../job/jobHeading.ts'
import { scoreFacts } from '../job/scoreText.ts'
import { spokenPosting } from '../job/spokenPosting.ts'
import { updateCount } from '../job/updateText.ts'
import { WebLink } from '../job/WebLink.tsx'
import { Facts } from '../panel/Facts.tsx'
import { NoLongerListed } from '../panel/NoLongerListed.tsx'
import { dayGiven } from '../wording/dayText.ts'
import { CloseJobForm } from './CloseJobForm.tsx'
import { OwnJobForm } from './OwnJobForm.tsx'

const NOT_READ = 'Could not load this job. Try again.'

const MARKED: Record<NonNullable<ListedOwnJob['marked']>, string> = {
  applied: 'You applied to this job.',
  passed: 'You passed on this job.',
}

/** What stands under the job in place of its buttons. */
type Doing = { correct: OwnJobAsSaid } | 'close' | { remove: number } | null

/**
 * A job that the person added, with what they can do about it. To correct one, it is read
 * again first: the list does not hold its text, and another tab may have changed it.
 *
 * `onChange` and `onRemove` send what they are asked and resolve to what it came to, the
 * second to how many updates would go when that is more than was said. Focus goes to the
 * job's title once what held it has left the page.
 */
export function OwnJobItem({
  job,
  isGone,
  held,
  onChange,
  onRemove,
  onUnsent,
}: {
  job: ListedOwnJob
  isGone: boolean
  held: boolean
  onChange: (correction: Correction) => Promise<SaveOutcome>
  onRemove: (losing: number, item: Element | null) => Promise<SaveOutcome | { updates: number }>
  onUnsent: OnUnsent
}) {
  const { getToken } = useAuth()
  const [doing, setDoing] = useState<Doing>(null)
  const [reading, setReading] = useState(false)
  const [problem, setProblem] = useState('')
  const item = useRef<HTMLLIElement>(null)
  const asked = useRef<AbortController>(undefined)
  useEffect(
    () => () => {
      asked.current?.abort()
    },
    [],
  )
  const about = spokenPosting(job)
  const busy = held || reading

  /** Shows what is done next, with focus on its first field, or on the title for none. */
  const show = (next: Doing): void => {
    const wasHere = focusHere(item.current)
    flushSync(() => {
      setProblem('')
      setDoing(next)
    })
    if (wasHere && (next === null || next === 'close' || 'correct' in next)) {
      const place = next === null ? null : item.current?.querySelector<HTMLElement>('form input')
      ;(place ?? jobHeading(item.current))?.focus()
    }
  }

  const correct = async (): Promise<void> => {
    asked.current?.abort()
    const { signal } = (asked.current = new AbortController())
    setProblem('')
    setReading(true)
    const read = await readOwnJob(getToken, job.posting_id, signal)
    if (read === 'aborted') {
      return
    }
    setReading(false)
    if (failed(read)) {
      setProblem(whyNot(read, NOT_READ))
    } else if (read.job === null) {
      setProblem(NO_LONGER_THERE)
    } else {
      show({ correct: read.job })
    }
  }

  const save = async (correction: Correction): Promise<SaveOutcome> => {
    const outcome = await onChange(correction)
    if (outcome === 'made') {
      show(null)
    }
    return outcome
  }

  const openAgain = async (): Promise<void> => {
    setProblem('')
    const outcome = await onChange({ closed_on: null })
    if (outcome === 'made') {
      show(null)
    } else if (outcome !== null) {
      setProblem(outcome.problem)
    }
  }

  const remove = async (losing: number): Promise<void> => {
    setProblem('')
    const outcome = await onRemove(losing, item.current)
    if (outcome !== null && outcome !== 'made') {
      if ('updates' in outcome) {
        show({ remove: outcome.updates })
      } else {
        setProblem(outcome.problem)
      }
    }
  }

  return (
    <li ref={item}>
      <h3 tabIndex={-1}>
        <WebLink to={job.url ?? ''}>{job.title}</WebLink>
      </h3>
      <p>{job.location === null ? job.company : `${job.company} · ${job.location}`}</p>
      {isGone && <NoLongerListed />}
      <Facts
        facts={[
          `Found ${dayGiven(job.found_at)}`,
          job.closed_at !== null && `Closed ${dayGiven(job.closed_at)}`,
          ...(job.score === null ? [] : scoreFacts(job.score, job.fit)),
        ]}
      />
      <Standing job={job} />
      {doing !== null && typeof doing === 'object' && 'correct' in doing && (
        <OwnJobForm
          job={doing.correct}
          name={`Change ${about}`}
          about={about}
          held={held}
          onSave={save}
          onUnsent={onUnsent}
          onCancel={() => {
            show(null)
          }}
        />
      )}
      {doing === 'close' && (
        <CloseJobForm
          about={about}
          held={held}
          onSave={(day) => save({ closed_on: day })}
          onUnsent={onUnsent}
          onCancel={() => {
            show(null)
          }}
        />
      )}
      {doing !== null && typeof doing === 'object' && 'remove' in doing && (
        <Confirm
          key={doing.remove}
          question={goesWithIt(doing.remove)}
          yes="Remove it"
          about={about}
          held={held}
          problem={problem}
          onYes={() => {
            void remove(doing.remove)
          }}
          onKeep={() => {
            show(null)
          }}
        />
      )}
      {doing === null && (
        <>
          <p>
            <button
              type="button"
              aria-disabled={busy}
              aria-label={`Change ${about}`}
              onClick={() => {
                if (!busy) {
                  void correct()
                }
              }}
            >
              Change
            </button>{' '}
            <button
              type="button"
              aria-disabled={busy}
              aria-label={job.closed_at === null ? `Close ${about}` : `Open again: ${about}`}
              onClick={() => {
                if (busy) {
                  return
                }
                if (job.closed_at === null) {
                  show('close')
                } else {
                  void openAgain()
                }
              }}
            >
              {job.closed_at === null ? 'Close' : 'Open again'}
            </button>{' '}
            <button
              type="button"
              aria-disabled={busy}
              aria-label={`Remove ${about}`}
              onClick={() => {
                if (!busy) {
                  show({ remove: 0 })
                }
              }}
            >
              Remove
            </button>
          </p>
          <p role="status">{reading ? 'Loading the job…' : ''}</p>
          <p role="alert">{problem}</p>
        </>
      )}
    </li>
  )
}

/** What is true of its rating, and which posting the other lists show for the job. */
function Standing({ job }: { job: ListedOwnJob }) {
  if (job.marked !== null) {
    return <p>{MARKED[job.marked]}</p>
  }
  const rating = ratingSentence(job)
  return (
    <>
      {rating !== '' && <p>{rating}</p>}
      {job.on_a_board && (
        <p>
          A job board has this job too, so your leads and your closed jobs show the board’s
          posting and not this one.
        </p>
      )}
    </>
  )
}

// A closed job is not rated any more, so one that never was is not waiting.
function ratingSentence({ scoring, closed_at }: ListedOwnJob): string {
  switch (scoring) {
    case 'scored':
      return ''
    case 'unreadable':
      return 'The rating that came back could not be read. It is not rated again.'
    case 'no_text':
      return closed_at === null ? 'No text yet, so it is not rated.' : 'Not rated.'
    case 'not_yet':
      return closed_at === null ? 'Not rated yet.' : 'Not rated, since it has closed.'
  }
}

// Only what they put on this posting goes: what they have on a board's posting stays.
function goesWithIt(losing: number): string {
  return losing === 0
    ? 'Remove this job? Its rating goes with it, and so does any mark, star, note or document that you put on it, and anything written about it.'
    : `Remove this job? Your application to it has ${updateCount(losing)}. ${losing === 1 ? 'It goes' : 'They go'} with it, and so does its rating, any star, note or document that you put on it, and anything written about it.`
}
