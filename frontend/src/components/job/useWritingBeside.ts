import { useRef, useState } from 'react'
import type { Lead } from '../../api/leads.ts'
import { spokenPosting } from './spokenPosting.ts'
import type { KeptOnRow, WritingBeside } from './writingBeside.ts'

// The form that adds an update has no Cancel, so its words are taken out by hand.
const NOT_SAVED_BESIDE =
  'What you typed beside this job is not saved. Save it, cancel it or take it out first.'

/**
 * What a list of jobs does for what is written beside each of them.
 *
 * `hold` is that of `useListPages`: it keeps a job on the page while words typed beside it
 * are not saved, in its note, a document or an update, and looks for one whose note or
 * documents only stand open. While there are such words, a panel does not mark the job, does
 * not search, and takes back no mark that keeps the job in its list: it asks `stops` or
 * `stopsSearch` first. The two sentences that say why, `refusal` and `stopped`, go with the
 * words.
 */
export function useWritingBeside(
  hold: (id: number, words?: boolean) => () => void,
  onWritten: (id: number, now: Partial<KeptOnRow> | null, said: string) => void,
) {
  // The jobs with words that are not saved, by how many of their forms hold some.
  const unsaved = useRef(new Map<number, { job: string; forms: number }>())
  // The job whose mark was not changed for them, while that is said beside it.
  const [refused, setRefused] = useState<number | null>(null)
  const [stopped, setStopped] = useState('')

  const count = (id: number, lead: Lead, by: number): void => {
    const forms = (unsaved.current.get(id)?.forms ?? 0) + by
    if (forms > 0) {
      unsaved.current.set(id, { job: spokenPosting(lead), forms })
    } else {
      unsaved.current.delete(id)
      setRefused((before) => (before === id ? null : before))
      setStopped('')
    }
  }

  const hasWords = (id: number): boolean => unsaved.current.has(id)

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
    /** Whether words typed beside the job are not saved, as this is asked. */
    hasWords,
    /** Whether the job's mark is not to be changed, which `refusal` then says beside it. */
    stops: (id: number): boolean => {
      const isStopped = hasWords(id)
      if (isStopped) {
        setRefused(id)
      }
      return isStopped
    },
    /** Why the job's mark was not changed, until its last words are gone or `forget`. */
    refusal: (id: number): string => (refused === id ? NOT_SAVED_BESIDE : ''),
    /** For when the person goes on to another change. */
    forget: (): void => {
      setRefused(null)
    },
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
