import type { Lead } from '../../api/leads.ts'
import { LeadBrief } from './LeadBrief.tsx'
import { LeadResume } from './LeadResume.tsx'
import type { Under } from './LeadWriting.tsx'
import type { AllWritings } from './useLeadWritings.ts'

/**
 * What a person can have written about a job, each kind behind a button of its
 * own. `listed` is the row of the list that says which of them there are. With
 * `onlyHeld` a kind shows only once it was opened here, as for a lead that was
 * just marked: one may be being written, and the list of jobs applied for offers
 * the rest.
 */
export function LeadWritings({
  lead,
  listed,
  under,
  writings: { briefs, resumes },
  onlyHeld = false,
}: {
  lead: Lead
  listed: { has_brief: boolean; has_resume: boolean }
  under: Under
  writings: AllWritings
  onlyHeld?: boolean
}) {
  const id = lead.posting_id
  return (
    <>
      {(!onlyHeld || briefs.held.has(id)) && (
        <LeadBrief lead={lead} listed={listed.has_brief} under={under} briefs={briefs} />
      )}
      {(!onlyHeld || resumes.held.has(id)) && (
        <LeadResume lead={lead} listed={listed.has_resume} under={under} resumes={resumes} />
      )}
    </>
  )
}
