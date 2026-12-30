import { spokenPosting } from './spokenPosting.ts'

/**
 * Brings the person to the box where they ask about their leads, with this job set
 * above it. The button has focus by the time `onAsk` is called.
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
        // Safari gives a pressed button no focus, and the job to go back to is found by
        // focus.
        event.currentTarget.focus()
        onAsk()
      }}
    >
      Ask about this job
    </button>
  )
}
