import type { Lead } from '../api/leads.ts'
import { briefAsText, briefParts, writtenFrom } from './briefText.ts'
import { LeadWriting, type Under, type Words, WrittenPart } from './LeadWriting.tsx'
import type { Briefs } from './useBriefs.ts'

const WORDS: Words = {
  offer: 'Write a brief',
  of: 'about',
  heading: 'Brief about this job',
  before:
    'It says what the job is, where you fit and by which words of your resume or of the skills in your profile, where you do not and how to speak of it, what to ask, and what the posting leaves out. It runs on your own Anthropic key, which pays for it. Anthropic is sent the posting, your profile, and the text of your resume as you checked it. It looks nothing up on the web.',
}

/** The brief about a job, which `LeadWriting` shows as it does anything written about one. */
export function LeadBrief({
  lead,
  listed,
  under,
  briefs,
}: {
  lead: Lead
  listed: boolean
  under: Under
  briefs: Briefs
}) {
  return (
    <LeadWriting
      lead={lead}
      listed={listed}
      under={under}
      writings={briefs}
      words={WORDS}
      asText={(brief, job) => briefAsText(job, brief)}
      body={(brief, partLevel) => (
        <>
          <p>{writtenFrom(brief)}</p>
          {briefParts(brief).map(({ heading, notes, lines }) => (
            <WrittenPart
              key={heading}
              heading={heading}
              level={partLevel}
              notes={notes}
              lines={lines}
            />
          ))}
        </>
      )}
    />
  )
}
