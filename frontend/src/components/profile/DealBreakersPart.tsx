import { useState } from 'react'
import { COMPANY_SIZE_NAMES, holdsShown, type CompanySize, type StoredSection } from '../../api/profile.ts'
import { MAX_INDUSTRIES, MAX_INDUSTRY_LENGTH } from '../../api/profileLimits.ts'
import { ChoiceSet } from '../controls/ChoiceSet.tsx'
import { SIZE_CHOICES } from '../controls/profileChoices.ts'
import { YesNoField } from '../controls/ProfileFields.tsx'
import { TextListEditor } from '../controls/TextListEditor.tsx'
import { SECTION_HEADINGS } from '../wording/sectionHeadings.ts'
import { ProfilePart } from './ProfilePart.tsx'
import { type ProfileReads, useProfilePart } from './useProfilePart.ts'

type DealBreakers = StoredSection<'/profile/deal-breakers'>

const NO_AGENCIES = 'No recruiting agencies'

/** Industries and company sizes ruled out, and whether agencies are. */
export function DealBreakersPart({
  stored,
  reads,
}: {
  stored: DealBreakers | null
  reads: ProfileReads
}) {
  const [industries, setIndustries] = useState(stored?.industries ?? [])
  const [sizes, setSizes] = useState<CompanySize[]>(stored?.company_sizes ?? [])
  const [noAgencies, setNoAgencies] = useState(stored?.no_agencies ?? false)
  const part = useProfilePart(
    '/profile/deal-breakers',
    stored,
    'Could not save your deal-breakers; your changes are still here',
    reads,
    show,
    shows,
  )

  function show(section: DealBreakers | null): void {
    setIndustries(section?.industries ?? [])
    setSizes(section?.company_sizes ?? [])
    setNoAgencies(section?.no_agencies ?? false)
  }

  function shows(section: DealBreakers | null): boolean {
    // A size unticked and ticked again goes to the end, and says the same there.
    return holdsShown(
      {
        industries: section?.industries ?? [],
        company_sizes: (section?.company_sizes ?? []).toSorted(),
        no_agencies: section?.no_agencies ?? false,
      },
      { industries, company_sizes: sizes.toSorted(), no_agencies: noAgencies },
    )
  }

  return (
    <ProfilePart
      heading={SECTION_HEADINGS.deal_breakers}
      part={part}
      onSave={() => {
        part.send(
          { industries, company_sizes: sizes, no_agencies: noAgencies },
          {
            industries,
            company_sizes: sizes.map((size) => COMPANY_SIZE_NAMES[size]),
            no_agencies: NO_AGENCIES,
          },
        )
      }}
    >
      <TextListEditor
        items={industries}
        onChange={(next) => {
          part.edit(() => setIndustries(next))
        }}
        onNotice={part.say}
        held={part.held}
        inputLabel="Add an industry you will not work in"
        itemNoun="industry you will not work in"
        listLabel="Industries you will not work in"
        oneNoun="An industry"
        pluralNoun="industries"
        cap={MAX_INDUSTRIES}
        maxLength={MAX_INDUSTRY_LENGTH}
      />
      <ChoiceSet
        legend="Company sizes you will not work for"
        choices={SIZE_CHOICES}
        selected={sizes}
        onChange={(next) => {
          part.edit(() => setSizes(next))
        }}
        held={part.held}
      />
      <YesNoField
        label={NO_AGENCIES}
        checked={noAgencies}
        held={part.held}
        onChange={(next) => {
          part.edit(() => setNoAgencies(next))
        }}
      />
    </ProfilePart>
  )
}
