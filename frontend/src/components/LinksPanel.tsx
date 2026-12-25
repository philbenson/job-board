import { useAuth } from '@clerk/react'
import {
  type FormEvent,
  useCallback,
  useEffect,
  useId,
  useRef,
  useState,
} from 'react'
import {
  addLink,
  type Link,
  type LinkAdd,
  type LinkRemoval,
  readLinks,
  removeLink,
} from '../api/links.ts'
import { withToken } from '../api/withToken.ts'
import { dateText } from './dateText.ts'
import { Facts } from './Facts.tsx'
import { focusHere } from './focusHere.ts'
import { scoreFacts } from './scoreText.ts'
import { spokenPosting } from './spokenPosting.ts'
import { isWebAddress } from './webAddress.ts'

// Each exchange touches a few rows, so a reply slower than this is no reply.
const EXCHANGE_TIMEOUT_MS = 5_000

// Without a session token there is nobody to ask for, which is no answer.
const NO_ANSWER = 'unavailable'

const LOADING = 'Loading your links…'
const ADDING = 'Adding the job…'
const REMOVING = 'Removing the job…'
const ADDED = 'Job added'
const ALREADY_THERE = 'That job is already in your links'
const REMOVED = 'Job removed'
const NOT_LOADED = 'Could not load your links.'
const NOT_REFRESHED = 'Could not refresh your links.'
const ADD_FAILED = 'Could not add the job. Try again.'
const REMOVE_FAILED = 'Could not remove the job. Try again.'
const NOTHING_PASTED = 'Paste the job’s address first.'

const SOURCE_NAMES: Record<Link['source'], string> = {
  greenhouse: 'Greenhouse',
  lever: 'Lever',
  ashby: 'Ashby',
}

const SCORING_SENTENCES: Record<NonNullable<Link['posting']>['scoring'], string> = {
  not_yet: 'Open. Not scored yet.',
  scored: 'Open, and scored.',
  unreadable: 'Open, but the score that came back could not be read.',
}

const MARKED_SENTENCES: Record<NonNullable<NonNullable<Link['posting']>['marked']>, string> = {
  applied: 'You applied to this job.',
  passed: 'You passed on this job.',
}

/**
 * The jobs the signed-in person added by address: a form to add one, and the
 * list, newest first, each with how it stands and a button to remove it.
 * Asks on mount, again each time the page comes back into view, after each
 * change, and each time `changes` does, as when a job is marked elsewhere on
 * the page, so what a daily reading found shows in a tab left open. Only
 * the newest answer is ever shown: a change gives up any read sent before it,
 * whose list may not hold it. A list already shown stays until a new one
 * replaces it.
 *
 * What was typed stays in the input until the job is added, and a refusal is
 * said beside it. Nothing of the pasted address is shown anywhere else: a job
 * links to the address its board gives, and one no board has given yet is
 * named by its source, board and number.
 *
 * The status and alert lines stay on the page, empty when there is nothing to
 * say, so a screen reader hears each change of their words. A failed removal
 * and a failed read have a line each, since they often come together, and a
 * change to one must not hide or repeat the other. While a request runs the
 * buttons are held with aria-disabled rather than disabled, which would drop
 * keyboard focus to the page, and their handlers do nothing. When a button
 * that held focus leaves the page, focus goes to the heading. A refused add
 * puts focus back in the input, unless the person has left the form.
 */
export function LinksPanel({ changes = 0 }: { changes?: number }) {
  const { getToken } = useAuth()
  // The newest list the service gave, kept through any failure since.
  const [links, setLinks] = useState<Link[] | null>(null)
  // Whether the newest read was a failure.
  const [failed, setFailed] = useState(false)
  // The read the person is waiting on; a refresh keeps quiet.
  const [reading, setReading] = useState<'first' | 'retry' | null>('first')
  const [busy, setBusy] = useState<'adding' | 'removing' | null>(null)
  const [address, setAddress] = useState('')
  const [status, setStatus] = useState('')
  const [addProblem, setAddProblem] = useState('')
  // The link the last removal failed for, said while that job is listed: a
  // removal no answer came to may have been made, and a later list shows it.
  const [notRemoved, setNotRemoved] = useState<number | null>(null)
  const headingId = useId()
  const problemId = useId()
  const heading = useRef<HTMLHeadingElement>(null)
  const addressInput = useRef<HTMLInputElement>(null)
  const retryButton = useRef<HTMLButtonElement>(null)
  // Aborted when the panel goes, so no answer lands on a panel that has gone.
  const lifetime = useRef<AbortController | null>(null)
  const newestRead = useRef<AbortController | null>(null)

  const load = useCallback((): void => {
    newestRead.current?.abort()
    const controller = new AbortController()
    newestRead.current = controller
    void withToken(
      getToken,
      EXCHANGE_TIMEOUT_MS,
      controller.signal,
      readLinks,
      NO_ANSWER,
    ).then((read) => {
      if (read === 'aborted') {
        return
      }
      setReading(null)
      if (read === 'unavailable') {
        setFailed(true)
        return
      }
      setFailed(false)
      setLinks(read.links)
      // Retry leaves the page with this answer; the heading stays.
      if (retryButton.current !== null && document.activeElement === retryButton.current) {
        heading.current?.focus()
      }
    })
  }, [getToken])

  useEffect(() => {
    const controller = new AbortController()
    lifetime.current = controller

    function loadWhenVisible() {
      if (document.visibilityState === 'visible') {
        load()
      }
    }

    load()
    document.addEventListener('visibilitychange', loadWhenVisible)
    return () => {
      document.removeEventListener('visibilitychange', loadWhenVisible)
      controller.abort()
      newestRead.current?.abort()
    }
  }, [load])

  // The read on mount is the effect above's.
  useEffect(() => {
    if (changes > 0) {
      load()
    }
  }, [changes, load])

  const retry = (): void => {
    if (reading !== null) {
      return
    }
    setReading('retry')
    setFailed(false)
    load()
  }

  const add = async (event: FormEvent<HTMLFormElement>): Promise<void> => {
    event.preventDefault()
    const form = event.currentTarget
    const signal = lifetime.current?.signal
    if (signal === undefined || busy !== null) {
      return
    }
    setStatus('')
    setNotRemoved(null)
    if (address.trim() === '') {
      setAddProblem(NOTHING_PASTED)
      addressInput.current?.focus()
      return
    }
    setBusy('adding')
    setStatus(ADDING)
    setAddProblem('')
    const outcome: LinkAdd | 'aborted' = await withToken(
      getToken,
      EXCHANGE_TIMEOUT_MS,
      signal,
      (token, requestSignal) => addLink(token, address, requestSignal),
      NO_ANSWER,
    )
    if (outcome === 'aborted') {
      return
    }
    setBusy(null)
    if (outcome === 'unavailable' || 'refused' in outcome) {
      setStatus('')
      setAddProblem(outcome === 'unavailable' ? ADD_FAILED : outcome.refused)
      if (focusHere(form)) {
        addressInput.current?.focus()
      }
      return
    }
    const { link, added } = outcome
    setStatus(added ? ADDED : ALREADY_THERE)
    setAddress('')
    setLinks((shown) => shown && withLink(shown, link))
    load()
  }

  const remove = async (link: Link): Promise<void> => {
    const signal = lifetime.current?.signal
    if (signal === undefined || busy !== null) {
      return
    }
    setBusy('removing')
    setStatus(REMOVING)
    setAddProblem('')
    setNotRemoved(null)
    const button = document.activeElement
    const outcome: LinkRemoval | 'aborted' = await withToken(
      getToken,
      EXCHANGE_TIMEOUT_MS,
      signal,
      (token, requestSignal) => removeLink(token, link.id, requestSignal),
      NO_ANSWER,
    )
    if (outcome === 'aborted') {
      return
    }
    setBusy(null)
    if (outcome === 'unavailable') {
      setStatus('')
      setNotRemoved(link.id)
      return
    }
    setStatus(REMOVED)
    // Its button leaves the page with it; focus moved since is left alone.
    if (document.activeElement === button || document.activeElement === document.body) {
      heading.current?.focus()
    }
    setLinks((shown) => shown && shown.filter(({ id }) => id !== link.id))
    load()
  }

  const held = busy !== null
  const removeFailed = links?.some(({ id }) => id === notRemoved) ?? false
  let readProblem = ''
  if (failed) {
    readProblem = links === null ? NOT_LOADED : NOT_REFRESHED
  }

  return (
    <section aria-labelledby={headingId}>
      <h2 id={headingId} ref={heading} tabIndex={-1}>
        Add a job by its link
      </h2>
      <p>
        Paste the address of a job on Greenhouse, Lever or Ashby. Boards are
        read once a day, so a job you add shows its details after the next
        reading. Jobs are scored once you have saved a working model key and a
        target title; past the limit for 24 hours, they wait for a later run.
      </p>
      <form
        noValidate
        onSubmit={(event) => {
          void add(event)
        }}
      >
        <label>
          Job address{' '}
          <input
            ref={addressInput}
            type="url"
            name="address"
            autoComplete="off"
            value={address}
            readOnly={busy === 'adding'}
            aria-invalid={addProblem !== ''}
            aria-describedby={problemId}
            onChange={(event) => {
              setAddress(event.target.value)
            }}
          />
        </label>{' '}
        <button type="submit" aria-disabled={held}>
          Add
        </button>
        <p id={problemId} role="alert">
          {addProblem}
        </p>
      </form>
      <p role="status">{reading === null || busy !== null ? status : LOADING}</p>
      <p role="alert">{removeFailed ? REMOVE_FAILED : ''}</p>
      <p role="alert">{readProblem}</p>
      {(failed || reading === 'retry') && (
        <button
          ref={retryButton}
          type="button"
          aria-disabled={reading !== null}
          onClick={retry}
        >
          Retry <span className="visually-hidden">links</span>
        </button>
      )}
      {links !== null &&
        (links.length === 0 ? (
          <p>No jobs added yet.</p>
        ) : (
          <>
            <p>
              A job you remove keeps its score, but leaves your leads if nothing
              else reads its board.
            </p>
            <ul aria-label="Jobs you added, newest first">
              {links.map((link) => (
                <LinkItem
                  key={link.id}
                  link={link}
                  held={held}
                  onRemove={() => {
                    void remove(link)
                  }}
                />
              ))}
            </ul>
          </>
        ))}
    </section>
  )
}

function LinkItem({
  link,
  held,
  onRemove,
}: {
  link: Link
  held: boolean
  onRemove: () => void
}) {
  const { posting } = link
  return (
    <li>
      <h3>
        {posting !== null && isWebAddress(posting.url) ? (
          <a href={posting.url} target="_blank" rel="noopener noreferrer">
            {posting.title}
          </a>
        ) : (
          (posting?.title ?? numberedName(link))
        )}
      </h3>
      {posting !== null && (
        <p>
          {posting.location === null
            ? posting.company
            : `${posting.company} · ${posting.location}`}
        </p>
      )}
      <p>{standing(link)}</p>
      {posting !== null && posting.marked !== null && <p>{MARKED_SENTENCES[posting.marked]}</p>}
      {posting !== null && posting.score !== null && (
        <>
          <Facts facts={scoreFacts(posting.score, posting.fit)} />
          <p>{posting.reason}</p>
        </>
      )}
      <p>Added {dateText(link.pasted_at)}</p>
      <button
        type="button"
        aria-disabled={held}
        aria-label={`Remove ${spokenName(link)}`}
        onClick={onRemove}
      >
        Remove
      </button>
    </li>
  )
}

function spokenName(link: Link): string {
  return link.posting === null ? numberedName(link) : spokenPosting(link.posting)
}

// What a job is called while no board has given its title.
function numberedName(link: Link): string {
  return `Job ${link.external_id} on the ${SOURCE_NAMES[link.source]} board ${link.board}`
}

function standing(link: Link): string {
  switch (link.state) {
    case 'waiting':
      return 'Waiting for its board to be read.'
    case 'open':
      return link.posting === null ? '' : openSentence(link.posting)
    case 'closed':
      return 'Closed. Its board no longer lists it.'
    case 'not_listed':
      return 'Not found. Its board was read and does not list this job.'
    case 'not_reached':
      return 'Its board could not be read. It is tried again each day. Check the address if this lasts.'
  }
}

// A marked job is not scored any more, so one that never was is not waiting.
function openSentence({ marked, scoring }: NonNullable<Link['posting']>): string {
  return marked !== null && scoring === 'not_yet'
    ? 'Open. Not scored, since you marked it.'
    : SCORING_SENTENCES[scoring]
}

// The list with `link` in it: in its place when it was there, or first.
function withLink(shown: Link[], link: Link): Link[] {
  return shown.some(({ id }) => id === link.id)
    ? shown.map((other) => (other.id === link.id ? link : other))
    : [link, ...shown]
}
