import { isWebAddress } from './webAddress.ts'

/**
 * Credits Jobicy, by name and with a link to the job there. Its feed may be used
 * on that condition (read on 2026-12-24), so every list that can show one of its
 * jobs shows this too. The other sources get no line. A second source to credit
 * needs its own name here, chosen by `source`, and its own terms read: they may
 * ask for more than a name and a link.
 *
 * Nothing ties the name here to the fetcher's list of sources
 * (fetcher/internal/sources/sources.go) or to the source whose jobs are other
 * employers' (backend/src/job_board/postings/duplicates.py); CLAUDE.md names every place
 * a new source is written.
 *
 * `inline` puts it in the middle of a sentence, rather than on a line of its own.
 */
export function SourceCredit({
  posting,
  inline = false,
}: {
  posting: { source: string; url: string }
  inline?: boolean
}) {
  if (posting.source !== 'jobicy') {
    return null
  }
  const credit = (
    <>
      From{' '}
      {isWebAddress(posting.url) ? (
        <a href={posting.url} target="_blank" rel="noopener noreferrer">
          Jobicy
        </a>
      ) : (
        'Jobicy'
      )}
    </>
  )
  return inline ? <> ({credit})</> : <div>{credit}</div>
}
