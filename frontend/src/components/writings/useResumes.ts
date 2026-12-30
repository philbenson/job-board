import { useCallback, useEffect, useId, useState } from 'react'
import type { FailureCode } from '../../api/interview.ts'
import type { ModelProvider } from '../../api/modelProviders.ts'
import {
  type ResumeOfJob,
  type WrittenResume,
  fetchTailoredResume,
  saveTailoredResumeEdit,
  throwTailoredResumeAway,
  writeTailoredResume,
} from '../../api/tailoredResumes.ts'
import { resumeAsStored } from '../controls/storedText.ts'
import { useAskBeforeLeaving } from '../controls/useAskBeforeLeaving.ts'
import { type Kind, type Writings, useWritings } from './useWritings.ts'

/**
 * What a person has typed in the place of a resume and not saved, and which one
 * they began from, with its text as it was put in the box. `job` is the resume's
 * job by name, for when no list shows it any more.
 */
export type Typed = {
  job: string
  text: string
  from: { id: number; edits: number; text: string }
}

/** Whether letting go of it would lose something they typed. */
export function wouldBeLost({ text, from }: Typed): boolean {
  return text !== from.text
}

/** What they typed so, by the posting of its job. */
export type Typing = {
  typed: ReadonlyMap<number, Typed>
  type: (id: number, now: Typed) => void
  /** Forgets what they typed for a job, unless they have typed on since it was this. */
  letGo: (id: number, text: string) => void
  /**
   * Hears which jobs a list shows, by the list's own name, as it shows others, and
   * whether a read of the list is under way.
   */
  lists: (list: string, ids: number[], isRead: boolean) => void
  /** What they would lose of jobs that no list shows, so that no box holds it. */
  adrift: [id: number, typed: Typed][]
  /** Whether a list is being read, which may then show a job that has left another. */
  isRead: boolean
}

export type Resumes = Writings<ResumeOfJob, WrittenResume> &
  Typing & {
    /**
     * Saves their own text in the place of the resume shown, or with null goes
     * back to what was written. Resolves to whether that was done.
     */
    save: (id: number, shown: WrittenResume, text: string | null) => Promise<boolean>
  }

const RESUME: Kind<ResumeOfJob, WrittenResume> = {
  noun: 'tailored resume',
  read: fetchTailoredResume,
  write: writeTailoredResume,
  throwAway: throwTailoredResumeAway,
  writtenIn: (of) => of.resume,
  without: (of) => ({ ...of, resume: null }),
}

/**
 * What a person types over their tailored resumes, for more than one list to
 * share. It is nowhere but on this page, so while there is any the browser asks
 * before the page is left, closed or loaded again. A list read again may no longer
 * have the job, as when its posting closes: `adrift` holds what was typed for such
 * a one, for a panel to show, since the browser would ask about it all the same.
 */
export function useTyping(): Typing {
  const [typed, setTyped] = useState<ReadonlyMap<number, Typed>>(new Map())
  const type = useCallback((id: number, now: Typed) => {
    setTyped((before) => new Map(before).set(id, now))
  }, [])
  const letGo = useCallback((id: number, text: string) => {
    setTyped((before) =>
      before.get(id)?.text === text ? new Map([...before].filter(([one]) => one !== id)) : before,
    )
  }, [])
  const [listed, setListed] = useState<ReadonlyMap<string, { ids: number[]; isRead: boolean }>>(
    new Map(),
  )
  const lists = useCallback((list: string, ids: number[], isRead: boolean) => {
    setListed((before) => new Map(before).set(list, { ids, isRead }))
  }, [])
  const unsaved = [...typed].filter(([, one]) => wouldBeLost(one))
  useAskBeforeLeaving(unsaved.length > 0)
  const all = [...listed.values()]
  const shown = new Set(all.flatMap(({ ids }) => ids))
  return {
    typed,
    type,
    letGo,
    lists,
    adrift: unsaved.filter(([id]) => !shown.has(id)),
    isRead: all.some((list) => list.isRead),
  }
}

/**
 * The tailored resumes opened in one list of jobs, held as `useWritings` holds
 * anything written, and what the person types over them. That is kept apart from
 * the resumes, until it is let go: it may be an hour's work, and reading a resume
 * again must not lose it. Give `typing` where a job can go from one list to
 * another with what was typed for it, and `isRead`, whether the list is being read.
 */
export function useResumes(
  listed: number[],
  provider: ModelProvider | null,
  onEnded: (failure: FailureCode | null) => void,
  typing?: Typing,
  onRefused?: () => void,
  isRead = false,
): Resumes {
  const resumes = useWritings(RESUME, listed, provider, onEnded, onRefused)
  const own = useTyping()
  const typed = typing ?? own
  const { lists } = typed
  const list = useId()
  // The numbers as one string, since the list of them is another on every draw.
  const ids = listed.join()
  useEffect(() => {
    lists(list, ids === '' ? [] : ids.split(',').map(Number), isRead)
    return () => {
      lists(list, [], false)
    }
  }, [lists, list, ids, isRead])

  function save(id: number, shown: WrittenResume, text: string | null): Promise<boolean> {
    return resumes.change(
      id,
      {
        doing: 'saving',
        ask: (getToken, signal) => saveTailoredResumeEdit(getToken, id, shown, text, signal),
        wasMade: ({ resume }) =>
          resume !== null &&
          resume.id === shown.id &&
          // Every save that was made counts, so with the same count this one was not.
          resume.edits !== shown.edits &&
          isKeptAs(resume.edited, text),
        mayBeMadeBefore: true,
        notMade: 'Could not save that. Try again.',
        notKnown: 'Could not tell whether that was saved. Try again: it is safe to press twice.',
      },
      text === null ? 'put-back' : 'saved',
    )
  }

  return { ...resumes, ...typed, save }
}

/** Whether what the service keeps is what it would make of the text sent. */
function isKeptAs(kept: string | null, sent: string | null): boolean {
  return kept === null || sent === null
    ? kept === sent
    : resumeAsStored(kept) === resumeAsStored(sent)
}
