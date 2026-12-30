import { PartHeading } from '../panel/PartHeading.tsx'
import { PAGE_PARTS } from '../panel/partsOfThePage.ts'
import { DroppedPostings } from './DroppedPostings.tsx'
import { FilterWords } from './FilterWords.tsx'

/**
 * What the title checks keep from being rated for the signed-in person: the words
 * they rule out of a title, and the postings dropped by those words, by a level
 * below theirs or by a language they lack. Each part reads and fails on its own.
 */
export function FilteredOutPanel() {
  return (
    <section aria-labelledby={PAGE_PARTS.filteredOut.id}>
      <PartHeading part={PAGE_PARTS.filteredOut} />
      <p>
        A posting is dropped by its title, before your model key is spent on it, when the title
        holds one of your words, names a level below the ones you want, or names programming
        languages and none of your skills.
      </p>
      <FilterWords />
      <DroppedPostings />
    </section>
  )
}
