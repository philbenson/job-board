import { useAuth } from '@clerk/react'
import { useEffect, useRef, useState } from 'react'
import type { FailureCode } from '../../api/interview.ts'
import type { Lead } from '../../api/leads.ts'
import type { ModelProvider } from '../../api/modelProviders.ts'
import { failed, type GetToken, isFinal, whyNot } from '../../api/request.ts'
import type { Read, ThrownAway, WritingStanding } from '../../api/writings.ts'
import { spokenPosting } from '../job/spokenPosting.ts'
import type { Left } from '../panel/LeftToday.tsx'
import { LOST_TOUCH, usePoll } from '../panel/usePoll.ts'
import { failureSentence } from '../wording/modelFailures.ts'

const NOT_READ = 'Could not load this. Close it and open it again to try.'
const NOT_THROWN =
  'Could not tell whether that was thrown away. Try again: it is safe to press twice.'

/**
 * A kind of thing a model writes about a job when asked: what the pages call it,
 * how the service is asked for it, and where in the answer what was written is.
 */
export type Kind<Of extends WritingStanding, Written extends { id: number }> = {
  /** What one is called inside a sentence, as "brief"; more of them end in an s. */
  noun: string
  read: (getToken: GetToken, postingId: number, signal: AbortSignal) => Promise<Read<Of>>
  /** `shown` is the one the page shows, which the next takes the place of. */
  write: (
    getToken: GetToken,
    postingId: number,
    shown: Written | null,
    signal: AbortSignal,
  ) => Promise<Read<Of>>
  throwAway: (
    getToken: GetToken,
    postingId: number,
    shown: Written,
    signal: AbortSignal,
  ) => Promise<ThrownAway>
  writtenIn: (of: Of) => Written | null
  /** The same, with none written. */
  without: (of: Of) => Of
}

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
  /** As the service last gave it, or null until it has. */
  of: Of | null
  doing: 'reading' | 'asking' | 'saving' | 'throwing' | null
  /** What to say while the newest read of one being written has failed. */
  lostTouch: string
  said: Said | null
  problem: string
  /** Whether `said` or `problem` was set while what it is about was out of sight. */
  unseen: boolean
  /**
   * Whether a change was sent and nothing has told since if it was made, so that
   * what stands may be another than `of`.
   */
  unsure: boolean
  /**
   * Whether the service refused to read it when it was opened. What the person typed
   * over a resume is then shown all the same.
   */
  refused: boolean
}

/** A change to send, and what tells that it was made and says that it was not. */
export type Change<Of> = {
  doing: 'asking' | 'saving'
  ask: (getToken: GetToken, signal: AbortSignal) => Promise<Read<Of>>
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

export type Writings<Of extends WritingStanding, Written extends { id: number }> = {
  kind: Kind<Of, Written>
  held: ReadonlyMap<number, Held<Of>>
  /** Whose key is saved, or null where none is known. */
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

/**
 * Whether something under way with it could change it, and so holds its buttons. A read
 * could not.
 */
export function isHeld(one: Held<WritingStanding> | undefined): boolean {
  const doing = one?.doing ?? null
  return one?.of?.running === true || (doing !== null && doing !== 'reading')
}

export function whyNotWritten(
  of: WritingStanding | null,
  noun: string,
  provider: ModelProvider | null,
): string {
  return of === null || of.failure === null
    ? ''
    : `Your ${noun} was not written. ${failureSentence(of.failure, provider)}`
}

/**
 * Those of one kind opened in one list of jobs, by the posting shown; `listed` holds
 * those the list shows now. They are kept by the list and not by the job on it, so that
 * one stays as it was when the list is read again, and one being written is followed to
 * its end when its job leaves the list or the person closes it. What came of such a one
 * is said by the job's name in `said` and `problem`, for the list to show in its own
 * lines until `forget`, or until it is opened.
 *
 * Nothing is asked about a job until one is opened on it. It is read at each opening,
 * unless something is under way with it, and again as `usePoll` does while it is being
 * written. `onEnded` hears of each that a poll, or the answer to asking for it, finds
 * ended while the list is on the page, with why it was not written, or null, and not of
 * one that any other read finds so; `onRefused` of each asked for that the service
 * would not begin, whatever for.
 *
 * An ask whose answer was lost is followed by a read before anything is said of it:
 * asked twice, it is paid for twice. So is one the service refused, since what is shown
 * may be behind what another tab did.
 */
export function useWritings<Of extends WritingStanding, Written extends { id: number }>(
  kind: Kind<Of, Written>,
  listed: number[],
  provider: ModelProvider | null,
  onEnded: (failure: FailureCode | null) => void,
  onRefused: () => void = () => {},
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
    put(id, { of, doing: null, lostTouch: '', unsure: false })
    setLeft(of)
  }

  /** Says what came of a request, which is over with that. */
  function tell(id: number, said: Said | null, problem: string): void {
    const inSight = newest.current.get(id)?.open === true && onList.current.includes(id)
    put(id, { said, problem, doing: null, unseen: !inSight })
  }

  function ended(id: number, of: Of): void {
    show(id, of)
    tell(id, kind.writtenIn(of) !== null && of.failure === null ? 'written' : null, '')
    onEnded(of.failure)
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
    const now = await kind.read(getToken, id, signal)
    if (now === 'aborted') {
      return null
    }
    if (!failed(now)) {
      if (isDone(now.stands)) {
        return now.stands
      }
      show(id, now.stands)
    }
    tell(id, null, message)
    return null
  }

  const beingWritten = (): number[] =>
    [...newest.current].filter(([, { of }]) => of?.running === true).map(([id]) => id)

  const running = [...held.values()].filter(({ of }) => of?.running === true).length
  usePoll(running, async (signal) => {
    const goOn = await Promise.all(
      beingWritten().map(async (id) => {
        const got = await kind.read(getToken, id, signal)
        const { of } = newest.current.get(id) ?? { of: null }
        if (got === 'aborted') {
          return false
        }
        if (!failed(got)) {
          if (got.stands.running) {
            show(id, got.stands)
          } else {
            ended(id, got.stands)
          }
        } else if (typeof got === 'object') {
          put(id, { of: of && { ...of, running: false }, lostTouch: '' })
          tell(id, null, got.refused)
        } else {
          put(id, { lostTouch: whyNot(got, LOST_TOUCH) })
          return !isFinal(got)
        }
        return true
      }),
    )
    return goOn.includes(true)
  })

  /**
   * Shows what is written about a job, which is read now unless something is under way
   * with it.
   */
  async function open(lead: Lead): Promise<void> {
    const id = lead.posting_id
    const before = newest.current.get(id)
    const fresh = { of: null, doing: null, lostTouch: '', said: null, problem: '' } as const
    newest.current = new Map(newest.current).set(id, {
      ...(before ?? fresh),
      job: spokenPosting(lead),
      open: true,
      unseen: false,
      unsure: before?.unsure ?? false,
      refused: false,
    })
    setHeld(newest.current)
    if (before !== undefined && (before.doing !== null || before.of?.running === true)) {
      return
    }
    const signal = newRequest(id)
    put(id, { doing: 'reading', problem: '' })
    const got = await kind.read(getToken, id, signal)
    if (got === 'aborted') {
      return
    }
    if (failed(got)) {
      put(id, {
        doing: null,
        problem: whyNot(got, NOT_READ),
        refused: typeof got === 'object',
      })
    } else {
      show(id, got.stands)
    }
  }

  /** Puts what is written about a job out of sight. One being written goes on. */
  function close(id: number): void {
    unsay(id)
    put(id, { open: false })
  }

  /** Takes back what was last said about a job. What is under way with it goes on. */
  function unsay(id: number): void {
    put(id, { said: null, problem: '' })
  }

  /** Resolves to how things stand with the change made, or to null once told why not. */
  async function sent(
    id: number,
    { doing, ask, wasMade, mayBeMadeBefore = false, notMade, notKnown }: Change<Of>,
  ): Promise<Of | null> {
    const signal = newRequest(id)
    put(id, { doing, said: null, problem: '' })
    const outcome = await ask(getToken, signal)
    const now = outcome === 'unknown' ? await kind.read(getToken, id, signal) : outcome
    if (now === 'aborted') {
      return null
    }
    if (failed(now)) {
      if (typeof now === 'object') {
        return refused(id, now.refused, signal, mayBeMadeBefore ? wasMade : undefined)
      }
      if (outcome === 'unknown') {
        put(id, { unsure: true })
      }
      tell(id, null, whyNot(now, outcome === 'unknown' ? notKnown : notMade))
    } else if (outcome === 'unknown' && !wasMade(now.stands)) {
      show(id, now.stands)
      tell(id, null, notMade)
    } else {
      return now.stands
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
      ask: async (getToken, signal) => {
        const got = await kind.write(getToken, id, kind.writtenIn(before), signal)
        if (typeof got === 'object' && 'refused' in got) {
          onRefused()
        }
        return got
      },
      wasMade: (of) => wasAsked(of, before),
      notMade: `Could not ask for your ${kind.noun}. Try again.`,
      notKnown: `Could not tell whether your ${kind.noun} is being written. Close this and open it again to see before you ask again.`,
    })
    if (now?.running === true) {
      show(id, now)
    } else if (now !== null) {
      // It had ended by the time the answer came, so no poll watches it end.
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
   * Throws a job's brief or resume away for good. One written since is never thrown
   * away, and is shown in its place. Resolves to whether that settled it: when it did
   * not, the thing may still be there, and the person can press again.
   */
  async function throwAway(id: number, shown: Written): Promise<boolean> {
    const signal = newRequest(id)
    put(id, { doing: 'throwing', said: null, problem: '' })
    const outcome = await kind.throwAway(getToken, id, shown, signal)
    if (outcome === 'aborted') {
      return false
    }
    if (typeof outcome === 'object') {
      await refused(id, outcome.refused, signal)
      return true
    }
    if (outcome !== 'thrown-away') {
      tell(id, null, whyNot(outcome, NOT_THROWN))
      return false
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
    // While there is something to say of a change, only that is said: why the last one
    // was not written is older news.
    problem: byName(
      ({ of, said, problem }) =>
        problem || (said === null ? whyNotWritten(of, kind.noun, provider) : ''),
    ),
    open,
    close,
    write,
    change,
    throwAway,
    unsay,
    forget,
  }
}

/**
 * What a list has to say in one of its lines, each thing after the last, which
 * gets a full stop if it has no end of its own: read out without one, "Saved"
 * would be the start of the next.
 */
export function joined(...said: (string | false)[]): string {
  const all = said.filter((one): one is string => one !== false && one !== '')
  return all
    .map((one, at) => (at < all.length - 1 && !/[.!?…]$/.test(one) ? `${one}.` : one))
    .join(' ')
}

/**
 * Whether one was asked for although the answer was lost. The number of the last one
 * asked for about this job tells, whatever became of it. How many are left does not: it
 * changes with requests for other jobs too, and grows again as old requests stop
 * counting.
 */
function wasAsked(now: WritingStanding, before: WritingStanding): boolean {
  return (now.last_asked ?? 0) > (before.last_asked ?? 0)
}
