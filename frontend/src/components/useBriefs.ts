import { useAuth } from '@clerk/react'
import { useEffect, useRef, useState } from 'react'
import {
  BRIEF_TIMEOUT_MS,
  type BriefOfJob,
  type BriefRead,
  type WrittenBrief,
  fetchBrief,
  throwBriefAway,
  writeBrief,
} from '../api/briefs.ts'
import type { Lead } from '../api/leads.ts'
import type { ModelProvider } from '../api/modelProviders.ts'
import { withToken } from '../api/withToken.ts'
import { failureSentence } from './interviewFailures.ts'
import { spokenPosting } from './spokenPosting.ts'
import { usePoll } from './usePoll.ts'

const NOT_READ = 'Could not load this. Close it and open it again to try.'
const NOT_ASKED = 'Could not ask for your brief. Try again.'
const NOT_KNOWN =
  'Could not tell whether your brief is being written. Close this and open it again to see before you ask again.'
const NOT_THROWN =
  'Could not tell whether that was thrown away. Try again: it is safe to press twice.'

/** What came of a brief last, and how the list says it of one that is out of sight. */
type Said = 'written' | 'thrown-away'
const SAID_ELSEWHERE: Record<Said, string> = {
  written: 'its brief is written, and is kept with the job.',
  'thrown-away': 'its brief is thrown away.',
}

/** A job whose brief has been opened in the list, and what is known of it. */
export type HeldBrief = {
  job: string
  open: boolean
  /** The brief as the service last gave it, or null until it has. */
  of: BriefOfJob | null
  doing: 'reading' | 'asking' | 'throwing' | null
  /** Whether the newest read of one being written failed. */
  lostTouch: boolean
  said: Said | null
  problem: string
  /** Whether the last two were not in sight as they came. */
  unseen: boolean
}

/** How many more briefs the person may ask for, over all their jobs. */
export type BriefsLeft = Pick<BriefOfJob, 'left' | 'a_day' | 'next_at'>

export type Briefs = ReturnType<typeof useBriefs>

const NONE: ReadonlyMap<number, HeldBrief> = new Map()

/** Why the last brief asked for was not written, or nothing when it was. */
export function whyNotWritten(of: BriefOfJob | null, provider: ModelProvider | null): string {
  return of === null || of.failure === null
    ? ''
    : `Your brief was not written. ${failureSentence(of.failure, provider)}`
}

/**
 * The briefs opened in one list of jobs, by the posting shown; `listed` holds
 * those the list shows now, and `provider` is whose key is saved, for each brief
 * to name as the one it is asked of. Kept by the list and not by the job on it, so that a
 * brief stays as it was when the list is read again, and one being written is
 * followed to its end when its job leaves the list or the person closes it. What
 * came of such a one is said by the job's name in `said` and `problem`, for the
 * list to show in its own lines until `forget`, or until the brief is opened.
 *
 * Nothing is asked of a job until its brief is opened, and then once, and again
 * as `usePoll` does while it is being written. `onEnded` hears once of each that
 * ended while the list was on the page, however it ended.
 *
 * An ask whose answer was lost is followed by a read before anything is said of
 * it: asked twice, it is paid for twice. So is one the service refused, since
 * what is shown may be behind what another tab did.
 */
export function useBriefs(
  listed: number[],
  provider: ModelProvider | null,
  onEnded: () => void,
) {
  const { getToken } = useAuth()
  const [held, setHeld] = useState(NONE)
  const [left, setLeft] = useState<BriefsLeft | null>(null)
  // `held` as the last change left it, and what the list shows, for an answer to
  // look at as it comes, which may be before the page shows either.
  const newest = useRef(held)
  const onList = useRef(listed)
  useEffect(() => {
    onList.current = listed
  })
  // The request out for each job, if one is: a newer one gives it up, so that no
  // read shows the brief as it was before the person asked for another.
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

  function change(id: number, fields: Partial<HeldBrief>): void {
    const before = newest.current.get(id)
    if (before !== undefined) {
      newest.current = new Map(newest.current).set(id, { ...before, ...fields })
      setHeld(newest.current)
    }
  }

  function show(id: number, of: BriefOfJob): void {
    change(id, { of, doing: null, lostTouch: false })
    setLeft(of)
  }

  /** Says what came of a request about a job's brief, which is over with that. */
  function tell(id: number, said: Said | null, problem: string): void {
    const inSight = newest.current.get(id)?.open === true && onList.current.includes(id)
    change(id, { said, problem, doing: null, unseen: !inSight })
  }

  function ended(id: number, of: BriefOfJob): void {
    show(id, of)
    tell(id, of.brief !== null && of.failure === null ? 'written' : null, '')
    onEnded()
  }

  function read(id: number, signal: AbortSignal): Promise<BriefRead> {
    return withToken(
      getToken,
      BRIEF_TIMEOUT_MS,
      signal,
      (token, requestSignal) => fetchBrief(token, id, requestSignal),
      'unavailable',
    )
  }

  /** Says why the service would not do as it was asked, by the brief as it stands. */
  async function refused(id: number, message: string, signal: AbortSignal): Promise<void> {
    const stands = await read(id, signal)
    if (stands === 'aborted') {
      return
    }
    if (stands !== 'unavailable' && stands.kind === 'brief') {
      show(id, stands.of)
    }
    tell(id, null, message)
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
          change(id, { lostTouch: true })
        } else if (got.kind === 'refused') {
          change(id, { of: of && { ...of, running: false }, lostTouch: false })
          tell(id, null, got.message)
        } else if (got.of.running) {
          show(id, got.of)
        } else {
          ended(id, got.of)
        }
      }),
    )
  })

  /** Shows a job's brief, which is read now unless something is under way with it. */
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
    change(id, { doing: 'reading', problem: '' })
    const got = await read(id, signal)
    if (got === 'aborted') {
      return
    }
    if (got === 'unavailable') {
      change(id, { doing: null, problem: NOT_READ })
    } else if (got.kind === 'refused') {
      change(id, { doing: null, problem: got.message })
    } else {
      show(id, got.of)
    }
  }

  /** Puts a job's brief out of sight. One being written goes on. */
  function close(id: number): void {
    unsay(id)
    change(id, { open: false })
  }

  /** Takes back what was last said of a job's brief. What is under way with it goes on. */
  function unsay(id: number): void {
    change(id, { said: null, problem: '' })
  }

  /** Has a brief about the job written, in place of the one there is once it is done. */
  async function write(id: number): Promise<void> {
    const before = newest.current.get(id)?.of
    if (!before) {
      // Not read yet: were the answer lost, nothing would tell whether it was asked for.
      return
    }
    const signal = newRequest(id)
    change(id, { doing: 'asking', said: null, problem: '' })
    const outcome = await withToken(
      getToken,
      BRIEF_TIMEOUT_MS,
      signal,
      (token, requestSignal) => writeBrief(token, id, requestSignal),
      'unavailable',
    )
    const now = outcome === 'unavailable' ? await read(id, signal) : outcome
    if (now === 'aborted') {
      return
    }
    if (now === 'unavailable') {
      tell(id, null, NOT_KNOWN)
    } else if (now.kind === 'refused') {
      await refused(id, now.message, signal)
    } else if (outcome === 'unavailable' && !wasAsked(now.of, before)) {
      show(id, now.of)
      tell(id, null, NOT_ASKED)
    } else if (now.of.running) {
      show(id, now.of)
    } else {
      // Ended before its answer was given up on, so no poll watches it end.
      ended(id, now.of)
    }
  }

  /**
   * Throws a job's brief away for good, and never one written since, which is
   * shown in its place. Resolves to whether that settled it: one that may still
   * be there is worth asking for again.
   */
  async function throwAway(id: number, brief: WrittenBrief): Promise<boolean> {
    const signal = newRequest(id)
    change(id, { doing: 'throwing', said: null, problem: '' })
    const outcome = await withToken(
      getToken,
      BRIEF_TIMEOUT_MS,
      signal,
      (token, requestSignal) => throwBriefAway(token, id, brief.id, requestSignal),
      'unavailable',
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
    change(id, { of: of && { ...of, brief: null, failure: null } })
    tell(id, 'thrown-away', '')
    return true
  }

  function forget(): void {
    for (const id of newest.current.keys()) {
      change(id, { unseen: false })
    }
  }

  const outOfSight = [...held].filter(
    ([id, brief]) => brief.unseen && !(brief.open && listed.includes(id)),
  )
  const byName = (words: (brief: HeldBrief) => string): string =>
    joined(
      ...outOfSight.map(([, brief]) => words(brief) !== '' && `${brief.job}: ${words(brief)}`),
    )

  return {
    held,
    left,
    provider,
    said: byName(({ said }) => (said === null ? '' : SAID_ELSEWHERE[said])),
    problem: byName(({ of, problem }) => problem || whyNotWritten(of, provider)),
    open,
    close,
    write,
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
 * another job's brief too, and as an old one comes back to the day.
 */
function wasAsked(now: BriefOfJob, before: BriefOfJob): boolean {
  return (now.last_asked ?? 0) > (before.last_asked ?? 0)
}
