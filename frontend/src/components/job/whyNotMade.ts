import type { RefusedFields } from '../../api/refusals.ts'
import { type NoAnswer, whyNot } from '../../api/request.ts'
import type { Problems } from '../controls/useFormFields.ts'
import type { WritingBeside } from './writingBeside.ts'

/** What to say of a change that was not made, and of one that may have been. */
export type NotMadeWords = { notMade: string; unsure: string }

/** Why a change of what is kept beside a job shows as not made. The list is told that it may be. */
export function whyNotMade(
  came: RefusedFields | NoAnswer,
  said: NotMadeWords,
  onWritten: WritingBeside['onWritten'],
): { problem: string; fields?: Problems | undefined } {
  if (came === 'unknown') {
    onWritten(null)
    return { problem: said.unsure }
  }
  return {
    problem: whyNot(came, said.notMade),
    fields: typeof came === 'object' ? came.fields : undefined,
  }
}
