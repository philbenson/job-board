import { useState } from 'react'
import type { Typing } from '../writings/useResumes.ts'

/**
 * What was typed over a tailored resume whose job no list shows, to stand above the
 * leads. `isRead` is whether the leads are being read: a job that has just left a list
 * may be on its way to another, so its text waits until none is.
 */
export function useAdriftTexts(
  resumes: Typing,
  isRead: boolean,
): {
  /** What is shown above the leads, by the posting of its job. */
  texts: Typing['adrift']
  /** A sentence for each that came there since the last `forget`. */
  said: string[]
  /** For when the person asks for anything: what came there before is said no more. */
  forget: () => void
} {
  // The jobs off every list for which something typed is shown above the leads, and
  // those of them that came there since the person last asked for anything, which
  // the status line names: whoever hears the page would not know of it.
  const [knownAdrift, setKnownAdrift] = useState<number[]>([])
  const [newlyAdrift, setNewlyAdrift] = useState<number[]>([])

  // A job on its way from one list to the other is in neither until the other is
  // read, so one that has only now left them is judged once no list is being read.
  const isAnyRead = isRead || resumes.isRead
  const adrift = resumes.adrift.filter(([id]) => !isAnyRead || knownAdrift.includes(id))
  const adriftIds = adrift.map(([id]) => id)
  if (adriftIds.join() !== knownAdrift.join()) {
    setKnownAdrift(adriftIds)
    setNewlyAdrift((before) =>
      adriftIds.filter((id) => before.includes(id) || !knownAdrift.includes(id)),
    )
  }

  return {
    texts: adrift,
    said: adrift
      .filter(([id]) => newlyAdrift.includes(id))
      .map(([, { job }]) => `What you typed for ${job} is kept, above the leads.`),
    forget: () => {
      setNewlyAdrift([])
    },
  }
}
