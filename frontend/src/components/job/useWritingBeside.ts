import { useRef, useState } from 'react'
import type { Lead } from '../../api/leads.ts'
import { spokenPosting } from './spokenPosting.ts'
import type { KeptOnRow, WritingBeside } from './writingBeside.ts'

const NOT_SAVED_BESIDE = 'What you typed beside this job is not saved. Save it or cancel it first.'

/**
 * What a list of jobs does for what is written beside each of them.
 *
 * `hold` is that of `useListPages`: it keeps a job on the page while words typed beside it
 * are not saved, and looks for one whose note or documents only stand open. While there are
 * such words the page refuses to mark the job, to take a mark of it back or to search, and
 * says why: the panel asks `stops` or `stopsSearch` first.
 */
export function useWritingBeside(
  hold: (id: number, words?: boolean) => () => void,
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
      onOpen: () => hold(id, false),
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
    /** Why the job is not to be marked, or its mark taken back, now. Null when it can be. */
    stops: (id: number): string | null => (unsaved.current.has(id) ? NOT_SAVED_BESIDE : null),
    /** Whether a search is refused, which `stopped` then says until the words are gone. */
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
