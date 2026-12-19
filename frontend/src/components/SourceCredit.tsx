import { isWebAddress } from './webAddress.ts'

/**
 * Credits Jobicy, by name and with a link to the job there. Its feed may be
 * used on that condition, so every list that shows a posting shows this too.
 * The other sources ask for none, and get no line.
 *
 * Nothing ties the name here to the fetcher's list of sources
 * (fetcher/internal/sources/sources.go) or to the source whose jobs are other
 * employers' (backend/src/job_board/duplicates.py); CLAUDE.md names every place
 * a new source is written.
 */
export function SourceCredit({ posting }: { posting: { source: string; url: string } }) {
  if (posting.source !== 'jobicy') {
    return null
  }
  return (
    <div>
      From{' '}
      {isWebAddress(posting.url) ? (
        <a href={posting.url} target="_blank" rel="noopener noreferrer">
          Jobicy
        </a>
      ) : (
        'Jobicy'
      )}
    </div>
  )
}
