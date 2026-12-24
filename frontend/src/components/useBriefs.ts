import {
  type BriefOfJob,
  type WrittenBrief,
  fetchBrief,
  throwBriefAway,
  writeBrief,
} from '../api/briefs.ts'
import type { FailureCode } from '../api/interview.ts'
import type { ModelProvider } from '../api/modelProviders.ts'
import { type Kind, type Writings, useWritings } from './useWritings.ts'

export type Briefs = Writings<BriefOfJob, WrittenBrief>

const BRIEF: Kind<BriefOfJob, WrittenBrief> = {
  noun: 'brief',
  read: fetchBrief,
  write: (token, postingId, _shown, signal) => writeBrief(token, postingId, signal),
  throwAway: (token, postingId, shown, signal) =>
    throwBriefAway(token, postingId, shown.id, signal),
  writtenIn: (of) => of.brief,
  without: (of) => ({ ...of, brief: null }),
}

/** The briefs opened in one list of jobs, held as `useWritings` holds anything written. */
export function useBriefs(
  listed: number[],
  provider: ModelProvider | null,
  onEnded: (failure: FailureCode | null) => void,
): Briefs {
  return useWritings(BRIEF, listed, provider, onEnded)
}
