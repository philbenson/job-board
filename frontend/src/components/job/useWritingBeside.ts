import { useRef, useState } from 'react'
import type { Lead } from '../../api/leads.ts'
import { spokenPosting } from './spokenPosting.ts'
import type { KeptOnRow, WritingBeside } from './writingBeside.ts'

const NOT_SAVED_BESIDE = 'What you typed beside this job is not saved. Save it or cancel it first.'

/**
 * What a list of jobs does for what is written beside each of them.
 *
 * `hold` is that of `useListPages`: it keeps a job on the list while its note or its
 * documents stand open. No list can keep one that the person takes off it, by a mark or by a
 * search, so the panel asks `stops` first: such an act waits until the words beside the job
 * are saved or let go.
 */
export function useWritingBeside(
  hold: (id: number) => () => void,
  onWritten: (id: number, now: Partial<KeptOnRow> | null, said: string) => void,
) {
  // The jobs with words that are not saved, by how many of their forms hold some.
  const unsaved = useRef(new Map<number, { job: string; forms: number }>())
  const [stopped, setStopped] = useState('')

  const count = (id: number, lead: Lead, by: number): void => {
    const forms = (unsaved.current.get(id)?.forms ?? 0) + by
    if (forms > 0) {
      unsaved.current.set(id, { job: spokenPosting(lead), forms })
    } else {
      unsaved.current.delete(id)
      setStopped('')
    }
  }

  return {
    /** `id` is that of the item of the list. */
    of: (id: number, lead: Lead): WritingBeside => ({
      onOpen: () => hold(id),
      onUnsent: () => {
        const letGo = hold(id)
        count(id, lead, 1)
        return () => {
          count(id, lead, -1)
          letGo()
        }
      },
      onWritten: (now, said = '') => {
        onWritten(id, now, said)
      },
    }),
    /** Why the job is not to leave the list now, or null when it can. */
    stops: (id: number): string | null => (unsaved.current.has(id) ? NOT_SAVED_BESIDE : null),
    /** Whether another list has to wait, which `stopped` then says until the words are gone. */
    stopsSearch: (): boolean => {
      const [first] = unsaved.current.values()
      if (first !== undefined) {
        setStopped(`What you typed beside ${first.job} is not saved. Save it or cancel it first.`)
      }
      return first !== undefined
    },
    stopped,
  }
}
