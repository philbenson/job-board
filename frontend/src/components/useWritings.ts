import { useAuth } from '@clerk/react'
import { useEffect, useRef, useState } from 'react'
import type { FailureCode } from '../api/interview.ts'
import type { Lead } from '../api/leads.ts'
import type { ModelProvider } from '../api/modelProviders.ts'
import { withToken } from '../api/withToken.ts'
import {
  type Failure,
  type Read,
  type Standing,
  type ThrownAway,
  WRITING_TIMEOUT_MS,
} from '../api/writings.ts'
import { failureSentence } from './interviewFailures.ts'
import { spokenPosting } from './spokenPosting.ts'
import { usePoll } from './usePoll.ts'

const NOT_READ = 'Could not load this. Close it and open it again to try.'
const NOT_THROWN =
  'Could not tell whether that was thrown away. Try again: it is safe to press twice.'

/**
 * A kind of thing a model writes about a job when asked: what the pages call it,
 * how the service is asked for it, and where in the answer what was written is.
 */
export type Kind<Of extends Standing, Written extends { id: number }> = {
  /** What one is called inside a sentence, as "brief"; more of them end in an s. */
  noun: string
  read: (token: string, postingId: number, signal: AbortSignal) => Promise<Read<Of>>
  /** `shown` is the one the page shows, which the next takes the place of. */
  write: (
    token: string,
    postingId: number,
    shown: Written | null,
    signal: AbortSignal,
  ) => Promise<Read<Of>>
  throwAway: (
    token: string,
    postingId: number,
    shown: Written,
    signal: AbortSignal,
  ) => Promise<ThrownAway>
  writtenIn: (of: Of) => Written | null
  /** The same, with none written. */
  without: (of: Of) => Of
}

/** What came of one last. */
export type Said = 'written' | 'thrown-away' | 'saved' | 'put-back'

/** How a list says what came of one that is out of sight, after the job's name. */
const saidElsewhere = (said: Said, noun: string): string =>
  ({
    written: `its ${noun} is written, and is kept with the job.`,
    'thrown-away': `its ${noun} is thrown away.`,
    saved: `your changes to its ${noun} are saved.`,
    'put-back': `its ${noun} is as it was written.`,
  })[said]

/** A job on which one has been opened in the list, and what is known of it. */
export type Held<Of> = {
  job: string
  open: boolean
  /** It as the service last gave it, or null until it has. */
  of: Of | null
  doing: 'reading' | 'asking' | 'saving' | 'throwing' | null
  /** Whether the newest read of one being written failed. */
  lostTouch: boolean
  said: Said | null
  problem: string
  /** Whether the last two were not in sight as they came. */
  unseen: boolean
}

/** How many more the person may ask for, over all their jobs. */
export type Left = Pick<Standing, 'left' | 'a_day' | 'next_at'>

/** A change to send, and what tells that it was made and says that it was not. */
export type Change<Of> = {
  doing: 'asking' | 'saving'
  ask: (token: string, signal: AbortSignal) => Promise<Read<Of>>
  /** Whether it was made, by how things stand after an answer that was lost. */
  wasMade: (now: Of) => boolean
  /**
   * Whether it may be refused for having been made already, by an earlier press
   * whose answer was lost. `wasMade` then tells, before the refusal is said.
   */
  mayBeMadeBefore?: boolean
  notMade: string
  /** What to say while neither can be told. */
  notKnown: string
}

export type Writings<Of extends Standing, Written extends { id: number }> = {
  kind: Kind<Of, Written>
  held: ReadonlyMap<number, Held<Of>>
  /** Whose key is saved, for each to name as the one it is asked of. */
  provider: ModelProvider | null
  left: Left | null
  /** What to say of those out of sight, in the list's own two lines. */
  said: string
  problem: string
  open: (lead: Lead) => Promise<void>
  close: (id: number) => void
  write: (id: number) => Promise<void>
  /**
   * Sends a change to the one that stands and shows what it came to, with `said`
   * of it. Resolves to whether it was made.
   */
  change: (id: number, change: Change<Of>, said: Said) => Promise<boolean>
  throwAway: (id: number, shown: Written) => Promise<boolean>
  unsay: (id: number) => void
  forget: () => void
}

/** Whether what is under way with one holds what would change it. A read of it does not. */
export function isHeld(one: Held<Standing> | undefined): boolean {
  const doing = one?.doing ?? null
  return one?.of?.running === true || (doing !== null && doing !== 'reading')
}

/** Why the last one asked for was not written, or nothing when it was. */
export function whyNotWritten(
  of: Standing | null,
  noun: string,
  provider: ModelProvider | null,
): string {
  return of === null || of.failure === null
    ? ''
    : `Your ${noun} was not written. ${failureSentence(of.failure, provider)}`
}

/**
 * Those of one kind opened in one list of jobs, by the posting shown; `listed`
 * holds those the list shows now, and `provider` is whose key is saved. Kept by
 * the list and not by the job on it, so that one stays as it was when the list
 * is read again, and one being written is followed to its end when its job leaves
 * the list or the person closes it. What came of such a one is said by the job's
 * name in `said` and `problem`, for the list to show in its own lines until
 * `forget`, or until it is opened.
 *
 * Nothing is asked of a job until one is opened on it, and then once, and again
 * as `usePoll` does while it is being written. `onEnded` hears once of each that
 * ended while the list was on the page, however it ended, with why it was not
 * written, or null.
 *
 * An ask whose answer was lost is followed by a read before anything is said of
 * it: asked twice, it is paid for twice. So is one the service refused, since
 * what is shown may be behind what another tab did.
 */
export function useWritings<Of extends Standing, Written extends { id: number }>(
  kind: Kind<Of, Written>,
  listed: number[],
  provider: ModelProvider | null,
  onEnded: (failure: FailureCode | null) => void,
): Writings<Of, Written> {
  const { getToken } = useAuth()
  const [held, setHeld] = useState<ReadonlyMap<number, Held<Of>>>(new Map())
  const [left, setLeft] = useState<Left | null>(null)
  // `held` as the last change left it, and what the list shows, for an answer to
  // look at as it comes, which may be before the page shows either.
  const newest = useRef(held)
  const onList = useRef(listed)
  useEffect(() => {
    onList.current = listed
  })
  // The request out for each job, if one is: a newer one gives it up, so that no
  // read shows how it stood before the person asked for another.
  const out = useRef(new Map<number, AbortController>())
  useEffect(() => {
    const requests = out.current
    return () => {
      for (const request of requests.values()) {
        request.abort()
      }
    }
  }, [])

  function newRequest(id: number): AbortSignal {
    out.current.get(id)?.abort()
    const request = new AbortController()
    out.current.set(id, request)
    return request.signal
  }

  function put(id: number, fields: Partial<Held<Of>>): void {
    const before = newest.current.get(id)
    if (before !== undefined) {
      newest.current = new Map(newest.current).set(id, { ...before, ...fields })
      setHeld(newest.current)
    }
  }

  function show(id: number, of: Of): void {
    put(id, { of, doing: null, lostTouch: false })
    setLeft(of)
  }

  /** Says what came of a request about a job's one, which is over with that. */
  function tell(id: number, said: Said | null, problem: string): void {
    const inSight = newest.current.get(id)?.open === true && onList.current.includes(id)
    put(id, { said, problem, doing: null, unseen: !inSight })
  }

  function ended(id: number, of: Of): void {
    show(id, of)
    tell(id, kind.writtenIn(of) !== null && of.failure === null ? 'written' : null, '')
    onEnded(of.failure)
  }

  function send<T>(
    signal: AbortSignal,
    ask: (token: string, signal: AbortSignal) => Promise<T>,
  ): Promise<T | Failure> {
    return withToken(getToken, WRITING_TIMEOUT_MS, signal, ask, 'unavailable')
  }

  function read(id: number, signal: AbortSignal): Promise<Read<Of>> {
    return send(signal, (token, requestSignal) => kind.read(token, id, requestSignal))
  }

  /**
   * Says why the service would not do as it was asked, by how things stand: or
   * resolves to that, with nothing said, when `isDone` finds it done already.
   */
  async function refused(
    id: number,
    message: string,
    signal: AbortSignal,
    isDone: (now: Of) => boolean = () => false,
  ): Promise<Of | null> {
    const now = await read(id, signal)
    if (now === 'aborted') {
      return null
    }
    if (now !== 'unavailable' && now.kind === 'stands') {
      if (isDone(now.of)) {
        return now.of
      }
      show(id, now.of)
    }
    tell(id, null, message)
    return null
  }

  const beingWritten = (): number[] =>
    [...newest.current].filter(([, { of }]) => of?.running === true).map(([id]) => id)

  const running = [...held.values()].some(({ of }) => of?.running === true)
  usePoll(running, async (signal) => {
    await Promise.all(
      beingWritten().map(async (id) => {
        const got = await read(id, signal)
        const { of } = newest.current.get(id) ?? { of: null }
        if (got === 'aborted') {
          return
        }
        if (got === 'unavailable') {
          put(id, { lostTouch: true })
        } else if (got.kind === 'refused') {
          put(id, { of: of && { ...of, running: false }, lostTouch: false })
          tell(id, null, got.message)
        } else if (got.of.running) {
          show(id, got.of)
        } else {
          ended(id, got.of)
        }
      }),
    )
  })

  /** Shows a job's one, which is read now unless something is under way with it. */
  async function open(lead: Lead): Promise<void> {
    const id = lead.posting_id
    const before = newest.current.get(id)
    const fresh = { of: null, doing: null, lostTouch: false, said: null, problem: '' } as const
    newest.current = new Map(newest.current).set(id, {
      ...(before ?? fresh),
      job: spokenPosting(lead),
      open: true,
      unseen: false,
    })
    setHeld(newest.current)
    if (before !== undefined && (before.doing !== null || before.of?.running === true)) {
      return
    }
    const signal = newRequest(id)
    put(id, { doing: 'reading', problem: '' })
    const got = await read(id, signal)
    if (got === 'aborted') {
      return
    }
    if (got === 'unavailable') {
      put(id, { doing: null, problem: NOT_READ })
    } else if (got.kind === 'refused') {
      put(id, { doing: null, problem: got.message })
    } else {
      show(id, got.of)
    }
  }

  /** Puts a job's one out of sight. One being written goes on. */
  function close(id: number): void {
    unsay(id)
    put(id, { open: false })
  }

  /** Takes back what was last said of a job's one. What is under way with it goes on. */
  function unsay(id: number): void {
    put(id, { said: null, problem: '' })
  }

  /** Sends a change, and resolves to how things stand with it made, or to null once told why not. */
  async function sent(
    id: number,
    { doing, ask, wasMade, mayBeMadeBefore = false, notMade, notKnown }: Change<Of>,
  ): Promise<Of | null> {
    const signal = newRequest(id)
    put(id, { doing, said: null, problem: '' })
    const outcome = await send(signal, ask)
    const now = outcome === 'unavailable' ? await read(id, signal) : outcome
    if (now === 'aborted') {
      return null
    }
    if (now === 'unavailable') {
      tell(id, null, notKnown)
    } else if (now.kind === 'refused') {
      return refused(id, now.message, signal, mayBeMadeBefore ? wasMade : undefined)
    } else if (outcome === 'unavailable' && !wasMade(now.of)) {
      show(id, now.of)
      tell(id, null, notMade)
    } else {
      return now.of
    }
    return null
  }

  /** Has one about the job written, in place of the one there is once it is done. */
  async function write(id: number): Promise<void> {
    const before = newest.current.get(id)?.of
    if (!before) {
      // Not read yet: were the answer lost, nothing would tell whether it was asked for.
      return
    }
    const now = await sent(id, {
      doing: 'asking',
      ask: (token, signal) => kind.write(token, id, kind.writtenIn(before), signal),
      wasMade: (of) => wasAsked(of, before),
      notMade: `Could not ask for your ${kind.noun}. Try again.`,
      notKnown: `Could not tell whether your ${kind.noun} is being written. Close this and open it again to see before you ask again.`,
    })
    if (now?.running === true) {
      show(id, now)
    } else if (now !== null) {
      // Ended before its answer was given up on, so no poll watches it end.
      ended(id, now)
    }
  }

  async function change(id: number, wanted: Change<Of>, said: Said): Promise<boolean> {
    const now = await sent(id, wanted)
    if (now !== null) {
      show(id, now)
      tell(id, said, '')
    }
    return now !== null
  }

  /**
   * Throws a job's one away for good, and never one written since, which is
   * shown in its place. Resolves to whether that settled it: one that may still
   * be there is worth asking for again.
   */
  async function throwAway(id: number, shown: Written): Promise<boolean> {
    const signal = newRequest(id)
    put(id, { doing: 'throwing', said: null, problem: '' })
    const outcome = await send(signal, (token, requestSignal) =>
      kind.throwAway(token, id, shown, requestSignal),
    )
    if (outcome === 'aborted') {
      return false
    }
    if (outcome === 'unavailable') {
      tell(id, null, NOT_THROWN)
      return false
    }
    if (outcome !== 'thrown-away') {
      await refused(id, outcome.message, signal)
      return true
    }
    const { of } = newest.current.get(id) ?? { of: null }
    put(id, { of: of && { ...kind.without(of), failure: null } })
    tell(id, 'thrown-away', '')
    return true
  }

  function forget(): void {
    for (const id of newest.current.keys()) {
      put(id, { unseen: false })
    }
  }

  const outOfSight = [...held].filter(
    ([id, { unseen, open: isOpen }]) => unseen && !(isOpen && listed.includes(id)),
  )
  const byName = (words: (one: Held<Of>) => string): string =>
    joined(...outOfSight.map(([, one]) => words(one) !== '' && `${one.job}: ${words(one)}`))

  return {
    kind,
    held,
    left,
    provider,
    said: byName(({ said }) => (said === null ? '' : saidElsewhere(said, kind.noun))),
    problem: byName(({ of, problem }) => problem || whyNotWritten(of, kind.noun, provider)),
    open,
    close,
    write,
    change,
    throwAway,
    unsay,
    forget,
  }
}

/** What a list has to say in one of its lines, each thing after the last. */
export function joined(...said: (string | false)[]): string {
  return said.filter(Boolean).join(' ')
}

/**
 * Whether one whose answer was lost was asked for all the same. Told by the last
 * asked for about this job, whatever became of it: how many are left changes with
 * another job's too, and as an old one comes back to the day.
 */
function wasAsked(now: Standing, before: Standing): boolean {
  return (now.last_asked ?? 0) > (before.last_asked ?? 0)
}
