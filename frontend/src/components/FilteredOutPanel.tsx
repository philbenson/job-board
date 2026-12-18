import { useId } from 'react'
import { DroppedPostings } from './DroppedPostings.tsx'
import { FilterWords } from './FilterWords.tsx'

/**
 * What never reaches the model for the signed-in person: the words they rule
 * out of a title, and the postings dropped by those words, by a level below
 * theirs or by a language they lack. Each part reads and fails on its own.
 */
export function FilteredOutPanel() {
  const headingId = useId()
  return (
    <section aria-labelledby={headingId}>
      <h2 id={headingId}>Filtered out</h2>
      <p>
        A posting is dropped by its title, before your model key is spent on it, when the title
        holds one of your words, names a level below the ones you want, or names programming
        languages and none is in your skills.
      </p>
      <FilterWords />
      <DroppedPostings />
    </section>
  )
}
