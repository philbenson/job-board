import { useState } from 'react'
import { holdsShown, type StoredSection } from '../../api/profile.ts'
import { MAX_NEARBY_TITLES, MAX_TITLE_LENGTH } from '../../api/profileLimits.ts'
import { YesNoField } from '../controls/ProfileFields.tsx'
import { TextListEditor } from '../controls/TextListEditor.tsx'
import { LOWER_LEVEL } from '../wording/lowerLevel.ts'
import { SECTION_HEADINGS } from '../wording/sectionHeadings.ts'
import { ProfilePart } from './ProfilePart.tsx'
import { type ProfileReads, useProfilePart } from './useProfilePart.ts'

type TitleRange = StoredSection<'/profile/title-range'>

/** Titles close to the target titles, and whether one level down is fine. */
export function NearbyTitlesPart({
  stored,
  reads,
}: {
  stored: TitleRange | null
  reads: ProfileReads
}) {
  const [titles, setTitles] = useState(stored?.nearby_titles ?? [])
  const [lowerOk, setLowerOk] = useState(stored?.lower_level_ok ?? false)
  const part = useProfilePart(
    '/profile/title-range',
    stored,
    'Could not save your nearby titles; your changes are still here',
    reads,
    show,
    shows,
  )

  function show(section: TitleRange | null): void {
    setTitles(section?.nearby_titles ?? [])
    setLowerOk(section?.lower_level_ok ?? false)
  }

  function shows(section: TitleRange | null): boolean {
    return holdsShown(section ?? { nearby_titles: [], lower_level_ok: false }, {
      nearby_titles: titles,
      lower_level_ok: lowerOk,
    })
  }

  return (
    <ProfilePart
      heading={SECTION_HEADINGS.title_range}
      part={part}
      onSave={() => {
        part.send(
          { nearby_titles: titles, lower_level_ok: lowerOk },
          { nearby_titles: titles, lower_level_ok: LOWER_LEVEL },
        )
      }}
    >
      <TextListEditor
        items={titles}
        onChange={(next) => {
          part.edit(() => setTitles(next))
        }}
        onNotice={part.say}
        held={part.held}
        inputLabel="Add a nearby title"
        itemNoun="nearby title"
        listLabel="Your nearby titles"
        oneNoun="A nearby title"
        pluralNoun="nearby titles"
        cap={MAX_NEARBY_TITLES}
        maxLength={MAX_TITLE_LENGTH}
      />
      <YesNoField
        label={LOWER_LEVEL}
        checked={lowerOk}
        held={part.held}
        onChange={(next) => {
          part.edit(() => setLowerOk(next))
        }}
      />
    </ProfilePart>
  )
}
