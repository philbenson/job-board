import { spokenPosting } from './spokenPosting.ts'

/** Takes a job to the box to ask about the leads in. */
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
      onClick={onAsk}
    >
      Ask about this job
    </button>
  )
}
