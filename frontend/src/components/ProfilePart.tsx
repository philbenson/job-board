import { useId, useState, type ReactNode } from 'react'
import type { SectionRoute } from '../api/profile.ts'
import { type Unadded, UnaddedContext, unaddedSentence } from './unadded.ts'
import type { ProfilePart as Part } from './useProfilePart.ts'

type ProfilePartProps = {
  heading: string
  part: Pick<Part<SectionRoute>, 'answered' | 'held' | 'notice' | 'refuse' | 'saveLine'>
  /** Checks the part's own fields, then sends its body. */
  onSave: () => void
  children: ReactNode
}

/**
 * One part of the profile: its heading, whether it has been answered, its
 * editors, and its own Save with its two lines.
 *
 * Save stores the lists as they show. Text typed in an editor and not added
 * stops it, with a line that names the box: the page cannot tell a finished
 * item from one given up, and "Saved" beside it would say it was stored.
 */
export function ProfilePart({ heading, part, onSave, children }: ProfilePartProps) {
  const headingId = useId()
  const [unadded] = useState<Unadded>(() => new Map())

  function save(): void {
    const refusal = unaddedSentence(unadded, 'save')
    if (refusal === null) {
      onSave()
    } else {
      part.refuse(refusal)
    }
  }

  return (
    <section aria-labelledby={headingId}>
      <h3 id={headingId}>{heading}</h3>
      {!part.answered && <p>Not answered yet.</p>}
      <UnaddedContext value={unadded}>{children}</UnaddedContext>
      {/* Both status lines stay on the page and change their words, which
          is what a screen reader announces. */}
      <p role="status">{part.notice}</p>
      {/* Named for its part, after the word it shows, so a list of the
          page's buttons tells the nine apart and a spoken "Save" still
          matches. */}
      <button type="button" aria-disabled={part.held} onClick={save}>
        Save{' '}
        <span className="visually-hidden">{heading.toLowerCase()}</span>
      </button>
      <p role="status">{part.saveLine}</p>
    </section>
  )
}
