import type { OnUnsent } from '../controls/useUnsent.ts'

/** What the row of a job says of what is kept beside it. Not every list has every field. */
export type KeptOnRow = {
  own_fit: number | null
  still_weighing: string | null
  noted: boolean
  keeps_documents: boolean
}

/**
 * What the panel that lists a job does for what is written beside it. The first two are
 * called as something begins, and what they return as it ends.
 */
export type WritingBeside = {
  /** While what is kept stands open: a job that a save moves down the list is looked for. */
  onOpen: OnUnsent
  /** While words are typed and not saved: the job stays on the page, in the list or not. */
  onUnsent: OnUnsent
  /**
   * After a save, with what the row says now and what to say of it, or null for one that may
   * have been made.
   */
  onWritten: (now: Partial<KeptOnRow> | null, said?: string) => void
}
