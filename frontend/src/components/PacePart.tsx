import { useState } from 'react'
import type { StoredSection } from '../api/profile.ts'
import { BRIEF_CHOICES } from './profileChoices.ts'
import { ChoiceField, WholeNumberField } from './ProfileFields.tsx'
import { MAX_LEADS_PER_DAY } from './profileLimits.ts'
import { ProfilePart } from './ProfilePart.tsx'
import { wholeNumberFrom } from './profileText.ts'
import { SECTION_HEADINGS } from './sectionHeadings.ts'
import { type ProfileReads, useProfilePart } from './useProfilePart.ts'

type Pace = StoredSection<'/profile/pace'>

const LEADS = 'Leads a day'
const BRIEF = 'Write a brief for postings scored at least'

// The brief's choice as the select holds it: no briefs is the empty value.
function briefChoice(score: number | null): string {
  return score === null ? '' : String(score)
}

/**
 * How many postings a day the person would like, and the lowest score they would
 * want a brief from: both saved, and neither acted on yet, which it says.
 */
export function PacePart({ stored, reads }: { stored: Pace | null; reads: ProfileReads }) {
  const [leads, setLeads] = useState(stored === null ? '' : String(stored.leads_per_day))
  const [brief, setBrief] = useState(briefChoice(stored?.brief_from_score ?? null))
  const part = useProfilePart(
    '/profile/pace',
    stored,
    'Could not save your pace; your changes are still here',
    reads,
    show,
  )

  function show(section: Pace): void {
    setLeads(String(section.leads_per_day))
    setBrief(briefChoice(section.brief_from_score))
  }

  function sendAll(): void {
    if (part.held) {
      return
    }
    const leadsPerDay = wholeNumberFrom(leads, 1, MAX_LEADS_PER_DAY)
    if (leadsPerDay === null) {
      part.say(`Leads a day must be a whole number from 1 to ${MAX_LEADS_PER_DAY}`)
      return
    }
    part.send(
      { leads_per_day: leadsPerDay, brief_from_score: brief === '' ? null : Number(brief) },
      { leads_per_day: LEADS, brief_from_score: BRIEF },
    )
  }

  return (
    <ProfilePart heading={SECTION_HEADINGS.pace} part={part} onSave={sendAll}>
      <p>
        Neither of these is used yet: every lead is listed, and a brief is written when you ask
        for one under a lead.
      </p>
      <WholeNumberField
        label={LEADS}
        value={leads}
        held={part.held}
        onChange={(next) => {
          part.edit(() => setLeads(next))
        }}
      />
      <ChoiceField
        label={BRIEF}
        options={BRIEF_CHOICES}
        value={brief}
        held={part.held}
        onChange={(next) => {
          part.edit(() => setBrief(next))
        }}
      />
    </ProfilePart>
  )
}
