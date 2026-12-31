import { useAuth } from '@clerk/react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { flushSync } from 'react-dom'
import {
  addOwnJob,
  type Correction,
  correctOwnJob,
  type JobToAdd,
  type ListedOwnJob,
  type NamedOwnJob,
  readOwnJob,
  readOwnJobs,
  removeOwnJob,
} from '../../api/ownJobs.ts'
import type { RefusedFields } from '../../api/refusals.ts'
import { failed, type NoAnswer, type Outcome, whyNot } from '../../api/request.ts'
import { focusHere } from '../controls/focusHere.ts'
import { StatusLine } from '../controls/StatusLine.tsx'
import type { SaveOutcome } from '../controls/useFormFields.ts'
import { useStatusLine } from '../controls/useStatusLine.ts'
import { jobHeading } from '../job/jobHeading.ts'
import { PAGE_PARTS } from '../panel/pageParts.ts'
import { PartHeading } from '../panel/PartHeading.tsx'
import {
  countText,
  type Page,
  type PageRefs,
  type Reading,
  shownMore,
  useListPages,
} from '../panel/useListPages.ts'
import { OwnJobForm } from './OwnJobForm.tsx'
import { OwnJobItem } from './OwnJobItem.tsx'

const LOADING = 'Loading the jobs you added…'
const ADD_FAILED = 'Could not add the job. Try again.'
const ADD_UNSURE =
  'Could not tell whether the job was added. Add it again: a job that you have already is refused, and never added twice.'
const SAVE_FAILED = 'Could not save that. Try again.'
const SAVE_UNSURE =
  'Could not tell whether that was saved. Save it again: it is safe to press twice.'
const REMOVE_FAILED = 'Could not remove the job. Try again.'
const REMOVE_UNSURE =
  'Could not tell whether the job was removed. Try again: it is safe to press twice.'

function postingId(job: ListedOwnJob): number {
  return job.posting_id
}

/**
 * The jobs that the signed-in person added themselves, by the day they found them, the
 * newest first, with a form to add one. Each can be corrected, closed, opened again and
 * removed.
 *
 * What was typed stays through every refusal, and leaves only once the job is saved. A
 * change that had no answer may have been made, so the list is read again, and what is
 * said is safe to follow: the same job is never added twice. A removal of that kind is
 * looked up first, and then goes as if answered.
 *
 * One change is sent at a time, and holds the buttons of all. A held control has
 * `aria-disabled`, since `disabled` would drop keyboard focus. That stops no press, so its
 * handler must do nothing too. The status and alert lines stay on the page, for the reason
 * `StatusLine` gives.
 */
export function OwnJobsPanel({
  changes = 0,
  onChanged = () => {},
}: {
  /** Each new count has the list read again, as after a job is marked. */
  changes?: number
  /** Called after each change that the other lists of jobs show, or that may have been made. */
  onChanged?: () => void
}) {
  const { getToken } = useAuth()
  const heading = useRef<HTMLHeadingElement>(null)
  const countLine = useRef<HTMLParagraphElement>(null)
  const moreButton = useRef<HTMLButtonElement>(null)
  const refs: PageRefs = { heading, countLine, moreButton }
  const [said, say] = useStatusLine()
  const [held, setHeld] = useState(false)
  const lifetime = useRef<AbortController>(undefined)
  useEffect(() => {
    const controller = (lifetime.current = new AbortController())
    return () => {
      controller.abort()
    }
  }, [])
  const listShown = useCallback(
    (list: Page<ListedOwnJob>, asked: Reading, onMore: boolean): void => {
      if (asked === 'more') {
        say(shownMore(list, onMore))
      }
    },
    [say],
  )
  const { shown, rows, isGone, reading, failure, retry, more, refresh, changed, change, drop, hold } =
    useListPages(readOwnJobs, postingId, changes, refs, null, listShown)

  /** Sends one change, and resolves to null when another is out, or once the panel has gone. */
  async function send<Came>(
    running: string,
    ask: (signal: AbortSignal) => Promise<Outcome<Came>>,
  ): Promise<Came | NoAnswer | null> {
    const signal = lifetime.current?.signal
    if (held || signal === undefined) {
      return null
    }
    setHeld(true)
    say(running)
    const outcome = await ask(signal)
    if (outcome === 'aborted') {
      return null
    }
    setHeld(false)
    say('')
    return outcome as Came | NoAnswer
  }

  /** What a save came to; `made` is called when it was made. */
  function settled(
    outcome: { job: NamedOwnJob } | RefusedFields | NoAnswer | null,
    { made, notMade, unsure }: { made: (job: NamedOwnJob) => void; notMade: string; unsure: string },
  ): SaveOutcome {
    if (outcome === null) {
      return null
    }
    if (failed(outcome)) {
      if (outcome === 'unknown') {
        refresh()
        onChanged()
        return { problem: unsure }
      }
      // What is shown may be what did not fit. It is left until the next read, which could
      // take away the form that holds what was typed.
      changed()
      return {
        problem: whyNot(outcome, notMade),
        fields: typeof outcome === 'object' ? outcome.fields : undefined,
      }
    }
    made(outcome.job)
    refresh()
    onChanged()
    return 'made'
  }

  const add = async (says: Correction): Promise<SaveOutcome> => {
    // The form sends nothing until it has the two that a job must have.
    const toAdd = says as JobToAdd
    return settled(await send('Adding the job…', (signal) => addOwnJob(getToken, toAdd, signal)), {
      made: () => {
        say('Job added')
      },
      notMade: ADD_FAILED,
      unsure: ADD_UNSURE,
    })
  }

  const correct = async (job: ListedOwnJob, says: Correction): Promise<SaveOutcome> => {
    if (Object.keys(says).length === 0) {
      say('Nothing was changed')
      return 'made'
    }
    const outcome = await send('Saving…', (signal) =>
      correctOwnJob(getToken, job.posting_id, says, signal),
    )
    return settled(outcome, {
      made: ({ title, company }) => {
        flushSync(() => {
          say('Saved')
          // The title that focus goes to is the new one. The list brings the rest.
          change(job.posting_id, (now) => ({ ...now, title, company }))
        })
      },
      notMade: SAVE_FAILED,
      unsure: SAVE_UNSURE,
    })
  }

  const remove = async (
    job: ListedOwnJob,
    losing: number,
    item: Element | null,
  ): Promise<SaveOutcome | { updates: number }> => {
    let unsure = false
    const outcome = await send('Removing the job…', async (signal) => {
      const removal = await removeOwnJob(getToken, job.posting_id, losing, signal)
      if (removal !== 'unknown') {
        return removal
      }
      unsure = true
      const now = await readOwnJob(getToken, job.posting_id, signal)
      if (now === 'aborted' || failed(now)) {
        return now
      }
      unsure = false
      return now.job === null ? 'removed' : { refused: REMOVE_FAILED }
    })
    if (outcome === null) {
      return null
    }
    if (outcome !== 'removed') {
      if (typeof outcome === 'object' && 'updates' in outcome) {
        return { updates: outcome.updates }
      }
      if (unsure) {
        onChanged()
      }
      return { problem: whyNot(outcome, unsure ? REMOVE_UNSURE : REMOVE_FAILED) }
    }
    say('Job removed')
    if (focusHere(item)) {
      const beside = item?.nextElementSibling ?? item?.previousElementSibling
      const next = jobHeading(beside) ?? heading.current
      next?.focus()
    }
    drop(job.posting_id)
    onChanged()
    return 'made'
  }

  let problem = ''
  if (failure !== null) {
    const what = shown === null ? 'load' : 'refresh'
    problem = whyNot(
      failure.why,
      failure.of === 'more'
        ? 'Could not load more of your jobs. Try again.'
        : `Could not ${what} the jobs you added.`,
    )
  }

  return (
    <section aria-labelledby={PAGE_PARTS.ownJobs.id}>
      <PartHeading part={PAGE_PARTS.ownJobs} ref={heading} />
      <p>
        For a job from any site, a recruiter or a friend. No other person who uses this service
        sees what you add here. The company whose model key you use can be sent such a job, without
        its address, to rate it, to answer your question or to write about it. For a job on
        Greenhouse, Lever or Ashby,{' '}
        <a href={`#${PAGE_PARTS.links.id}`}>its link</a> is enough, and its details are then kept
        up to date.
      </p>
      <OwnJobForm name="Add a job" save="Add" about="this job" held={held} onSave={add} />
      <StatusLine {...said} />
      <p role="status">{reading === 'first' || reading === 'retry' ? LOADING : ''}</p>
      <p role="alert">{problem}</p>
      {((failure !== null && failure.of !== 'more') || reading === 'retry') && (
        <button type="button" aria-disabled={reading !== null} onClick={retry}>
          Retry <span className="visually-hidden">the jobs you added</span>
        </button>
      )}
      {shown !== null &&
        (rows.length === 0 ? (
          <p>None yet.</p>
        ) : (
          <>
            <ul aria-label="Jobs you added yourself, newest first">
              {rows.map((job) => (
                <OwnJobItem
                  key={job.posting_id}
                  job={job}
                  isGone={isGone(job.posting_id)}
                  held={held}
                  onChange={(says) => correct(job, says)}
                  onRemove={(losing, item) => remove(job, losing, item)}
                  onUnsent={() => hold(job.posting_id)}
                />
              ))}
            </ul>
            <p ref={countLine} tabIndex={-1}>
              {countText(shown)}.
            </p>
            {failure?.of === 'more' && <p>{problem}</p>}
            {shown.items.length < shown.total && (
              <button ref={moreButton} type="button" aria-disabled={reading !== null} onClick={more}>
                Show more <span className="visually-hidden">of the jobs you added</span>
              </button>
            )}
          </>
        ))}
    </section>
  )
}
