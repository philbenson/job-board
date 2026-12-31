import type { OnUnsent } from '../controls/useUnsent.ts'

/** What the row of a job says of what is kept beside it. Not every list has every field. */
export type KeptOnRow = {
  own_fit: number | null
  still_weighing: string | null
  noted: boolean
  keeps_documents: boolean
}

/**
 * What the panel that lists a job does for what is written beside it. The first two keep the
 * job on the list until what they return is called.
 */
export type WritingBeside = {
  /** While what is kept stands open. The save itself may move the job down the list. */
  onOpen: OnUnsent
  /** While words are typed and not saved. */
  onUnsent: OnUnsent
  /**
   * After a save, with what the row says now and what to say of it, or null for one that may
   * have been made.
   */
  onWritten: (now: Partial<KeptOnRow> | null, said?: string) => void
}
