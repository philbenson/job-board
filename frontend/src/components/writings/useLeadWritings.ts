import type { FailureCode } from '../../api/interview.ts'
import type { ModelProvider } from '../../api/modelProviders.ts'
import { type Briefs, useBriefs } from './useBriefs.ts'
import { type Resumes, type Typing, useResumes } from './useResumes.ts'
import { joined } from './useWritings.ts'

export type AllWritings = {
  briefs: Briefs
  resumes: Resumes
  /** What the list says of anything written whose job has left it, for its status line. */
  said: string
  /** Why one was not written whose job has left, for its alert line. */
  problem: string
  /** Takes both back, as when the person does something else in the list. */
  forget: () => void
}

/**
 * Everything written about the jobs of one list, each kind held apart, so that one of
 * each can be under way for the same job. `onEnded` is called after each, of any kind,
 * that is written or was not, with why it was not, or null, and `onRefused` after each
 * that the service would not begin. `isRead` is whether the list is being read, for
 * `typing` to know.
 */
export function useLeadWritings(
  listed: number[],
  provider: ModelProvider | null,
  onEnded: (failure: FailureCode | null) => void,
  typing?: Typing,
  onRefused?: () => void,
  isRead?: boolean,
): AllWritings {
  const briefs = useBriefs(listed, provider, onEnded, onRefused)
  const resumes = useResumes(listed, provider, onEnded, typing, onRefused, isRead)
  return {
    briefs,
    resumes,
    said: joined(briefs.said, resumes.said),
    problem: joined(briefs.problem, resumes.problem),
    forget: () => {
      briefs.forget()
      resumes.forget()
    },
  }
}
