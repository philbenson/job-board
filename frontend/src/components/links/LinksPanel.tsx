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
  readLinks,
  removeLink,
} from '../../api/links.ts'
import { failed, type GetToken, isFinal, type NoAnswer, type Outcome, type Refused, whyNot } from '../../api/request.ts'
import { LONGEST_ADDRESS } from '../../api/serviceLimits.ts'
import { focusHere } from '../controls/focusHere.ts'
import { ignoreHeldEnter } from '../controls/ignoreHeldEnter.ts'
import { showKeepingFocus } from '../controls/showKeepingFocus.ts'
import { scoreFacts } from '../job/scoreText.ts'
import { spokenPosting } from '../job/spokenPosting.ts'
import { isWebAddress } from '../job/webAddress.ts'
import { Facts } from '../panel/Facts.tsx'
import { PartHeading } from '../panel/PartHeading.tsx'
import { PAGE_PARTS } from '../panel/partsOfThePage.ts'
import { whenVisible } from '../panel/whenVisible.ts'
import { dayOfMoment } from '../wording/dayText.ts'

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
const ADD_UNSURE =
  'Could not tell whether the job was added. Try again: it is safe to add it twice.'
const REMOVE_UNSURE =
  'Could not tell whether the job was removed. Try again: it is safe to press twice.'
const NOTHING_PASTED = 'Paste the job’s address first.'

// The service's own sentence, `too-long` in its links/routes.py. A paste of far more,
// such as a whole page, is turned away before that is reached, so the page says it.
const TOO_LONG =
  `That address is too long. Paste only the job's own address, up to ${LONGEST_ADDRESS} characters.`

const SOURCE_NAMES: Record<Link['source'], string> = {
  greenhouse: 'Greenhouse',
  lever: 'Lever',
  ashby: 'Ashby',
}

const SCORING_SENTENCES: Record<NonNullable<Link['posting']>['scoring'], string> = {
  not_yet: 'Open. Not scored yet.',
  scored: 'Open, and scored.',
  unreadable: 'Open, but the score that came back could not be read. It is not scored again.',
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
 * replaces it. An add or a removal that had no answer may have been made, so
 * the panel reads the list before it says anything of either.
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
  // Why the newest read failed, if it did.
  const [notRead, setNotRead] = useState<NoAnswer | null>(null)
  // The read the person is waiting on; a refresh keeps quiet.
  const [reading, setReading] = useState<'first' | 'retry' | null>('first')
  const [busy, setBusy] = useState<'adding' | 'removing' | null>(null)
  const [address, setAddress] = useState('')
  const [status, setStatus] = useState('')
  // Why the job was not added, as far as is known. Only `unfit`, when the address
  // is why, marks it as wrong: no answer, a sign-in that ended or a limit reached
  // says nothing of it.
  const [addProblem, setAddProblem] = useState<{ says: string; unfit: boolean } | null>(null)
  // The link the last removal failed for, and what to say of it while that job
  // is listed: a removal that neither an answer nor a read told of may have
  // been made, and a later list shows it.
  const [notRemoved, setNotRemoved] = useState<{ id: number; says: string } | null>(null)
  const problemId = useId()
  const heading = useRef<HTMLHeadingElement>(null)
  const addressInput = useRef<HTMLInputElement>(null)
  // Aborted when the panel goes, so no answer lands on a panel that has gone.
  const lifetime = useRef<AbortController | null>(null)
  const newestRead = useRef<AbortController | null>(null)

  const load = useCallback((): void => {
    newestRead.current?.abort()
    const controller = new AbortController()
    newestRead.current = controller
    void readLinks(getToken, controller.signal).then((read) => {
      if (read === 'aborted') {
        return
      }
      if (failed(read)) {
        setReading(null)
        setNotRead(read)
        return
      }
      // Retry leaves the page with this answer, and so do the buttons of a link
      // removed in another tab; the heading stays.
      showKeepingFocus(heading.current, () => {
        setReading(null)
        setNotRead(null)
        setLinks(read.links)
      })
    })
  }, [getToken])

  useEffect(() => {
    const controller = new AbortController()
    lifetime.current = controller

    load()
    const stop = whenVisible(load)
    return () => {
      stop()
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
    setNotRead(null)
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
    const unfit = whyUnfit(address)
    if (unfit !== null) {
      setAddProblem({ says: unfit, unfit: true })
      addressInput.current?.focus()
      return
    }
    setBusy('adding')
    setStatus(ADDING)
    setAddProblem(null)
    const sent = await addLink(getToken, address, signal)
    const outcome = sent === 'unknown' ? await addedAfterAll(getToken, signal, address, links) : sent
    if (outcome === 'aborted') {
      return
    }
    setBusy(null)
    if (failed(outcome)) {
      setStatus('')
      setAddProblem({
        says: whyNot(outcome, sent === 'unknown' ? ADD_UNSURE : ADD_FAILED),
        unfit: typeof outcome === 'object' && outcome.unfit === true,
      })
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
    setAddProblem(null)
    setNotRemoved(null)
    const button = document.activeElement
    const sent = await removeLink(getToken, link.id, signal)
    const outcome =
      sent === 'unknown' ? await removedAfterAll(getToken, signal, link.id) : sent
    if (outcome === 'aborted') {
      return
    }
    setBusy(null)
    if (failed(outcome)) {
      setStatus('')
      setNotRemoved({ id: link.id, says: whyNot(outcome, REMOVE_FAILED) })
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
  const removeFailed = links?.some(({ id }) => id === notRemoved?.id) ?? false
  let readProblem = ''
  if (notRead !== null) {
    readProblem = whyNot(notRead, links === null ? NOT_LOADED : NOT_REFRESHED)
  }

  return (
    <section aria-labelledby={PAGE_PARTS.links.id}>
      <PartHeading part={PAGE_PARTS.links} ref={heading} />
      <p>
        Paste the whole address of a job on Greenhouse, Lever or Ashby, which
        starts with https://. Boards are read once a day, so a job you add
        shows its details after the next reading. The other jobs on its board
        can become leads too, for you and for others who added a job from it, or
        for everyone if the job board follows that board already. Jobs are scored
        once you have saved a working model key and a target title and your
        profile has gone half an hour without a change; past the limit for 24
        hours, they wait for a later run.
      </p>
      <form
        noValidate
        onKeyDown={ignoreHeldEnter}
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
            aria-invalid={addProblem?.unfit ?? false}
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
          {addProblem?.says}
        </p>
      </form>
      <p role="status">{reading === null || busy !== null ? status : LOADING}</p>
      <p role="alert">{removeFailed ? notRemoved?.says : ''}</p>
      <p role="alert">{readProblem}</p>
      {(notRead !== null || reading === 'retry') && (
        <button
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
              A job you remove keeps its score. It leaves your leads with the
              rest of its board, unless you added another job from it or the job
              board follows that board for everyone.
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

/** What is wrong with an address before the service is asked, or null when nothing is. */
function whyUnfit(address: string): string | null {
  if (address.trim() === '') {
    return NOTHING_PASTED
  }
  return address.length > LONGEST_ADDRESS ? TOO_LONG : null
}

// What an add that had no answer came to, by whether the list there is now holds
// the job of the address typed. Any other new job there may have been added from
// another page, and an add whose job is not there may still land.
async function addedAfterAll(
  getToken: GetToken,
  signal: AbortSignal,
  address: string,
  shown: Link[] | null,
): Promise<Outcome<{ link: Link; added: boolean }>> {
  const now = await readLinks(getToken, signal)
  if (now === 'aborted' || isFinal(now)) {
    return now
  }
  if (failed(now)) {
    return 'unknown'
  }
  const link = now.links.find((one) => isJobOf(address, one))
  return link === undefined
    ? 'unknown'
    : { link, added: !(shown?.some(({ id }) => id === link.id) ?? false) }
}

// Whether an address is that of a link's job. Each form the service takes has the
// board's name and the job's number as whole parts of its path (FORMS in the
// backend's links/addresses.py), in any letter case on some sources.
function isJobOf(address: string, { board, external_id }: Link): boolean {
  const parts = address.trim().toLowerCase().split(/[/?#]/)
  return parts.includes(board.toLowerCase()) && parts.includes(external_id.toLowerCase())
}

// What a removal that had no answer came to.
async function removedAfterAll(
  getToken: GetToken,
  signal: AbortSignal,
  id: number,
): Promise<'removed' | Refused | 'aborted'> {
  const now = await readLinks(getToken, signal)
  if (now === 'aborted') {
    return now
  }
  if (failed(now)) {
    return { refused: whyNot(now, REMOVE_UNSURE) }
  }
  return now.links.some((link) => link.id === id) ? { refused: REMOVE_FAILED } : 'removed'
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
      <p>Added {dayOfMoment(link.pasted_at)}</p>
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
      return 'Its board could not be read yet. It is tried again each day. Check the address if this lasts.'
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
