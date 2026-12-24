import { type Mark, type MarkKind, markLead, type MarkToMake, undoMark } from '../api/marks.ts'
import type { Standing } from '../api/standing.ts'
import { starLead } from '../api/stars.ts'
import { updateCount } from './updateText.ts'
import { type Looked, useMarking } from './useMarking.ts'

/**
 * The change was not made, as far as is known, with what to say of it. It may
 * still be made after this, so a list on show can no longer be read on from.
 */
export type NotMade = { notMade: string }

/** The job holds a mark of the other kind, made elsewhere, so this one was not saved. */
export type OtherMark = { refused: string; marked: Mark }

// The service's own refusal says to undo that mark first; here the lead shows
// it by then, with its Undo beside this.
const OTHER_KIND: Record<MarkKind, string> = {
  applied: 'That was not saved: you already marked this job as applied.',
  passed: 'That was not saved: you already passed on this job.',
}

/**
 * The changes of a lead that can be sent again with no harm: a mark, its undo
 * and a star, one at a time, for every panel that offers them. Each resolves
 * to what the service answered or, when its answer was lost, to what that
 * answer would have been, by how the lead then stands; to `notMade` when it was
 * not made or that cannot be told; and to null when there is nothing to say.
 * `held` and `ask` are those of `useMarking`.
 */
export function useLeadChanges() {
  const { held, ask, askOrLook } = useMarking()

  async function mark(postingId: number, toMake: MarkToMake) {
    const made = await askOrLook(postingId, (token, signal) =>
      markLead(token, postingId, toMake, signal),
    )
    return settled(made, 'saved', (standing) => markStands(standing, toMake))
  }

  /** `told` is how many updates the person was told would go with the mark. */
  async function undo(made: Mark, told = 0) {
    const undone = await askOrLook(made.posting_id, (token, signal) =>
      undoMark(token, made.posting_id, signal, told),
    )
    return settled(undone, 'undone', (standing) => undoStands(standing, made, told))
  }

  async function star(postingId: number, starred: boolean) {
    const saved = await askOrLook(postingId, (token, signal) =>
      starLead(token, postingId, starred, signal),
    )
    return settled(saved, 'saved', (standing) => (standing.starred === starred ? 'saved' : null))
  }

  return { held, ask, mark, undo, star }
}

/** `judge` gives what the change came to by how the lead stands, or null if it was not made. */
function settled<T, Judged>(
  outcome: T | Looked | null,
  done: 'saved' | 'undone',
  judge: (standing: Standing) => Judged | null,
): T | Judged | NotMade | null {
  if (!wasLookedUp(outcome)) {
    return outcome
  }
  const { stands } = outcome
  if (stands === 'unknown') {
    return {
      notMade: `We could not tell whether that was ${done}. Try again: it is safe to press twice.`,
    }
  }
  const judged = stands === 'unsent' ? null : judge(stands)
  return judged ?? { notMade: `That is not ${done} yet. Try again.` }
}

function wasLookedUp<T>(outcome: T | Looked | null): outcome is Looked {
  return typeof outcome === 'object' && outcome !== null && 'stands' in outcome
}

function markStands({ mark }: Standing, toMake: MarkToMake): { mark: Mark } | OtherMark | null {
  if (mark === null) {
    return null
  }
  if (mark.kind !== toMake.kind) {
    return { refused: OTHER_KIND[mark.kind], marked: mark }
  }
  // A pass there already, as from another tab, took the reason given now only
  // if it holds it. The service keeps one trimmed and in this form of Unicode.
  const reason = 'reason' in toMake ? toMake.reason?.trim().normalize('NFC') : undefined
  return !reason || mark.reason === reason ? { mark } : null
}

function undoStands(
  { mark }: Standing,
  undone: Mark,
  told: number,
): 'undone' | { refused: string; updates: number } | null {
  // One made since is another mark, which this undo did not ask about.
  if (mark?.posting_id !== undone.posting_id || mark.marked_at !== undone.marked_at) {
    return 'undone'
  }
  const updates = mark.updates.length
  return updates > told ? { refused: wouldLose(updates), updates } : null
}

/** What the service says when it refuses such an undo. */
function wouldLose(updates: number): string {
  return (
    `This application has ${updateCount(updates)}, which would go with it. ` +
    'To undo it all the same, use its Undo among the jobs you applied to.'
  )
}
