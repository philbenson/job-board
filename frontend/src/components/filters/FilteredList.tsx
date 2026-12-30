import type { ReactElement } from 'react'
import type { FilteredPosting, FilteredPostings } from '../../api/filters.ts'
import { SourceCredit } from '../job/SourceCredit.tsx'
import { isWebAddress } from '../job/webAddress.ts'

/**
 * Filtered postings in the order the backend gave them, each with the sentence
 * that says why, and how many there are past those shown. Everything from a
 * posting is shown as text.
 */
export function FilteredList({
  label,
  which,
  list,
  filtered,
}: {
  label: string
  /** Which of them a list cut short holds, as a sentence ends: "the newest". */
  which: string
  /** The list a word came from, as a sentence ends: "your list". */
  list: string
  filtered: FilteredPostings
}) {
  return (
    <>
      <ul aria-label={label}>
        {filtered.postings.map((posting) => (
          <li key={posting.posting_id}>
            <div>
              {isWebAddress(posting.url) ? (
                <a href={posting.url} target="_blank" rel="noopener noreferrer">
                  {posting.title}
                </a>
              ) : (
                posting.title
              )}
            </div>
            <div>{posting.company}</div>
            <SourceCredit posting={posting} />
            <div>
              <Reason posting={posting} list={list} />
            </div>
          </li>
        ))}
      </ul>
      {filtered.total > filtered.postings.length && (
        <p>
          Showing {filtered.postings.length} of {filtered.total}, {which}.
        </p>
      )}
    </>
  )
}

// The return type is declared so that a kind the backend adds fails the type
// check until it has its sentence here, and is never listed with no reason.
function Reason({ posting, list }: { posting: FilteredPosting; list: string }): ReactElement {
  const word = <em>{posting.word}</em>
  switch (posting.kind) {
    case 'word':
      return (
        <>
          The {/\s/.test(posting.word) ? 'words' : 'word'} {word} in {list}
        </>
      )
    case 'level':
      return <>Says {word}, a level below the ones you want</>
    case 'language':
      return <>Asks for {posting.word}, which is not in your skills</>
  }
}
