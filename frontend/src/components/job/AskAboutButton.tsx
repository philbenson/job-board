import { spokenPosting } from './spokenPosting.ts'

/**
 * Takes a job to the box to ask about the leads in. It has focus by the time `onAsk` is
 * called.
 */
export function AskAboutButton({
  posting,
  onAsk,
}: {
  posting: Parameters<typeof spokenPosting>[0]
  onAsk: () => void
}) {
  return (
    <button
      type="button"
      aria-label={`Ask about this job: ${spokenPosting(posting)}`}
      onClick={(event) => {
        // Safari gives a pressed button none, and the job to go back to is found by focus.
        event.currentTarget.focus()
        onAsk()
      }}
    >
      Ask about this job
    </button>
  )
}
