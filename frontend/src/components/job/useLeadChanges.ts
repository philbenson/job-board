import { changeUpdates, type UpdateChange } from '../../api/applicationUpdates.ts'
import { type Mark, type MarkKind, markLead, type MarkToMake, undoMark } from '../../api/marks.ts'
import type { RefusedForm } from '../../api/refusals.ts'
import { failed, type Outcome, type Refused } from '../../api/request.ts'
import { readStanding, type Standing } from '../../api/standing.ts'
import { starLead } from '../../api/stars.ts'
import { updateCount } from './updateText.ts'
import { type Looked, useMarking } from './useMarking.ts'

/**
 * The change was not made, as far as is known, with what to say of it: `notMade` beside
 * the lead, whose button can be pressed again, and `gone` once the list no longer holds
 * the lead, when there is nothing to press. It may still be made after this, so the
 * next read of a list on show has to start from its first page. With `newer` it was
 * refused, for a mark of that kind made since, which could not be read.
 */
export type NotMade = { notMade: string; gone: string; newer?: MarkKind }

/** The job holds a mark that is not as asked, with what to say of it. */
export type OtherMark = { refused: string; marked: Mark }

// The service's own refusal says to undo that mark first; here the lead shows
// it by then, with its Undo beside this.
const OTHER_KIND: Record<MarkKind, string> = {
  applied: 'That was not saved: you already marked this job as applied.',
  passed: 'That was not saved: you already passed on this job.',
}

const REASON_NOT_SAVED =
  'You already passed on this job, and the reason you just typed was not saved.'

const ANOTHER_MARK: Record<MarkKind, string> = {
  applied: 'This job has another mark now: you applied to it.',
  passed: 'This job has another mark now: you passed on it.',
}

// Where to look for a job: the list holds it as long as the mark on it stands.
const LOOK_AMONG: Record<MarkKind, string> = {
  applied: ' Look among the jobs you applied to.',
  passed: ' Look among the jobs you passed on.',
}

/**
 * The changes of a lead that can be sent again with no harm: a mark, its undo and a
 * star, one at a time, for every panel that offers them. Each resolves to what the
 * service answered or, when its answer was lost, to what that answer would have been,
 * by how the lead then stands; to `marked` when the job holds another mark than the one
 * asked for, or than the one undone, which is read when the service refuses the change
 * for that; to `notMade` when it was not made or that cannot be told; and to null when
 * there is nothing to say. `update` changes an application's updates. When its answer
 * was lost it resolves to "unknown", and nothing looks up whether it was made: the
 * panel has to say that.
 */
export function useLeadChanges() {
  const { getToken, held, ask, askOrLook } = useMarking()

  async function mark(postingId: number, toMake: MarkToMake) {
    type Made = Outcome<{ mark: Mark } | RefusedForm> | Looked
    const made = await askOrLook(postingId, async (signal): Promise<Made> => {
      const outcome = await markLead(getToken, postingId, toMake, signal)
      if (typeof outcome !== 'object' || !('other' in outcome)) {
        return outcome
      }
      const standing = await readStanding(getToken, postingId, signal)
      if (standing === 'aborted') {
        return standing
      }
      return failed(standing) ? { refused: outcome.refused } : { stands: standing }
    })
    return settled(made, 'saved', LOOK_AMONG[toMake.kind], (standing) =>
      markStands(standing, toMake),
    )
  }

  /** `told` is how many updates the person was told would go with the mark. */
  async function undo(made: Mark, told = 0) {
    const undone = await askOrLook(made.posting_id, async (signal) => {
      const outcome = await undoMark(getToken, made, signal, told)
      return typeof outcome === 'object' && 'newer' in outcome
        ? withNewerMark(outcome, await readStanding(getToken, made.posting_id, signal))
        : outcome
    })
    return settled(undone, 'undone', LOOK_AMONG[made.kind], (standing) =>
      undoStands(standing, made, told),
    )
  }

  async function star(postingId: number, starred: boolean) {
    const saved = await askOrLook(postingId, (signal) =>
      starLead(getToken, postingId, starred, signal),
    )
    return settled(saved, 'saved', '', (standing) =>
      standing.starred === starred ? 'saved' : null,
    )
  }

  function update(postingId: number, wanted: UpdateChange) {
    return ask((signal) => changeUpdates(getToken, postingId, wanted, signal))
  }

  return { held, mark, undo, star, update }
}

/**
 * `judge` says what the change came to by how the lead stands, or null if it was not
 * made; `look` says where to look for the job once its lead has gone.
 */
function settled<T, Judged>(
  outcome: T | Looked | null,
  done: 'saved' | 'undone',
  look: string,
  judge: (standing: Standing) => Judged | null,
): T | Judged | NotMade | null {
  if (!wasLookedUp(outcome)) {
    return outcome
  }
  const { stands } = outcome
  if (stands === 'unknown') {
    const unsure = `We could not tell whether that was ${done}.`
    return {
      notMade: `${unsure} Try again: it is safe to press twice.`,
      gone: unsure + look,
    }
  }
  const judged = stands === 'unsent' ? null : judge(stands)
  return (
    judged ?? {
      notMade: `That is not ${done} yet. Try again.`,
      gone: `That had not been ${done} yet.${look}`,
    }
  )
}

/** What an undo refused for a newer mark came to, by how the job then stands. */
function withNewerMark(
  { refused, newer }: Refused & { newer: MarkKind },
  standing: Outcome<Standing>,
): 'undone' | 'aborted' | OtherMark | NotMade {
  if (standing === 'aborted') {
    return standing
  }
  if (failed(standing)) {
    const said = refused + LOOK_AMONG[newer]
    return { notMade: said, gone: said, newer }
  }
  // That mark can have been taken back meanwhile.
  return standing.mark === null ? 'undone' : { refused, marked: standing.mark }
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
  // A pass there already, as from another tab, took the reason given now only if it
  // holds it. The service keeps one trimmed and in this form of Unicode, but drops more
  // that cannot be seen: then the reason is called not saved though it was, and the
  // pass is shown with the one it has.
  const reason = 'reason' in toMake ? toMake.reason?.trim().normalize('NFC') : undefined
  return !reason || mark.reason === reason ? { mark } : { refused: REASON_NOT_SAVED, marked: mark }
}

/** Whether two reads of a job's mark are of one mark, and not of one made after its undo. */
export function isSameMark(one: Mark, other: Mark): boolean {
  return one.posting_id === other.posting_id && one.marked_at === other.marked_at
}

function undoStands(
  { mark }: Standing,
  undone: Mark,
  told: number,
): 'undone' | OtherMark | { refused: string; updates: number } | null {
  if (mark === null) {
    return 'undone'
  }
  if (!isSameMark(mark, undone)) {
    return { refused: ANOTHER_MARK[mark.kind], marked: mark }
  }
  const updates = mark.updates.length
  return updates > told ? { refused: wouldLose(updates), updates } : null
}

/**
 * What the service says when it refuses such an undo: `_would_lose` in
 * `backend/src/job_board/marks/routes.py`, to be reworded with this.
 */
function wouldLose(updates: number): string {
  return (
    `This application has ${updateCount(updates)}, which would go with it. ` +
    'To undo it all the same, use its Undo among the jobs you applied to.'
  )
}
