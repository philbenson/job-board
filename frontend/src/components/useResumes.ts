import { useCallback, useEffect, useState } from 'react'
import {
  type ResumeOfJob,
  type WrittenResume,
  fetchResume,
  saveResumeEdit,
  throwResumeAway,
  writeResume,
} from '../api/tailoredResumes.ts'
import type { FailureCode } from '../api/interview.ts'
import type { ModelProvider } from '../api/modelProviders.ts'
import { composed } from './profileText.ts'
import { type Kind, type Writings, useWritings } from './useWritings.ts'

/**
 * What a person has typed in the place of a resume and not saved, and which one
 * they began from, with its text as it was put in the box.
 */
export type Typed = { text: string; from: { id: number; edits: number; text: string } }

/** What they typed so, by the posting of its job. */
export type Typing = {
  typed: ReadonlyMap<number, Typed>
  type: (id: number, now: Typed) => void
  /** Forgets what they typed for a job, unless they have typed on since it was this. */
  letGo: (id: number, text: string) => void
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
  read: fetchResume,
  write: writeResume,
  throwAway: throwResumeAway,
  writtenIn: (of) => of.resume,
  without: (of) => ({ ...of, resume: null }),
}

/**
 * What a person types over their tailored resumes, for more than one list to
 * share. It is nowhere but on this page, so while there is any the browser asks
 * before the page is left, closed or loaded again.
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
  const wouldBeLost = [...typed.values()].some(({ text, from }) => text !== from.text)
  useEffect(() => {
    if (!wouldBeLost) {
      return
    }
    const ask = (leaving: BeforeUnloadEvent) => {
      leaving.preventDefault()
    }
    window.addEventListener('beforeunload', ask)
    return () => {
      window.removeEventListener('beforeunload', ask)
    }
  }, [wouldBeLost])
  return { typed, type, letGo }
}

/**
 * The tailored resumes opened in one list of jobs, held as `useWritings` holds
 * anything written, and what the person types over them. That is kept apart from
 * the resumes, until it is let go: it may be an hour's work, and reading a resume
 * again must not lose it. Give `typing` where a job can go from one list to
 * another with what was typed for it.
 */
export function useResumes(
  listed: number[],
  provider: ModelProvider | null,
  onEnded: (failure: FailureCode | null) => void,
  typing?: Typing,
): Resumes {
  const resumes = useWritings(RESUME, listed, provider, onEnded)
  const own = useTyping()

  function save(id: number, shown: WrittenResume, text: string | null): Promise<boolean> {
    return resumes.change(
      id,
      {
        doing: 'saving',
        ask: (getToken, signal) => saveResumeEdit(getToken, id, shown, text, signal),
        wasMade: ({ resume }) =>
          resume !== null &&
          resume.id === shown.id &&
          isSameText(resume.edited, text),
        mayBeMadeBefore: true,
        notMade: 'Could not save that. Try again.',
        notKnown: 'Could not tell whether that was saved. Try again: it is safe to press twice.',
      },
      text === null ? 'put-back' : 'saved',
    )
  }

  return { ...resumes, ...(typing ?? own), save }
}

/** Whether the service kept this text: it tidies the ends of lines, and the empty ones. */
function isSameText(kept: string | null, sent: string | null): boolean {
  return kept === null || sent === null ? kept === sent : bare(kept) === bare(sent)
}

const bare = (text: string): string => composed(text).replaceAll(/\s+/gu, '')
