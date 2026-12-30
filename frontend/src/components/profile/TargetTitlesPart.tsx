import { useState } from 'react'
import { holdsShown } from '../../api/profile.ts'
import { MAX_TARGET_TITLES, MAX_TITLE_LENGTH } from '../../api/profileLimits.ts'
import { TextListEditor } from '../controls/TextListEditor.tsx'
import { SECTION_HEADINGS } from '../wording/sectionHeadings.ts'
import { ProfilePart } from './ProfilePart.tsx'
import { type ProfileReads, useProfilePart } from './useProfilePart.ts'

/** The job titles the person is looking for, which scoring reads. */
export function TargetTitlesPart({ stored, reads }: { stored: string[]; reads: ProfileReads }) {
  const [titles, setTitles] = useState(stored)
  const part = useProfilePart(
    '/profile/target-titles',
    stored,
    'Could not save your target titles; your changes are still here',
    reads,
    (section) => {
      setTitles(section ?? [])
    },
    (section) => holdsShown({ titles: section ?? [] }, { titles }),
  )

  return (
    <ProfilePart
      heading={SECTION_HEADINGS.target_titles}
      part={part}
      onSave={() => {
        part.send({ titles }, { titles })
      }}
    >
      <TextListEditor
        items={titles}
        onChange={(next) => {
          part.edit(() => setTitles(next))
        }}
        onNotice={part.say}
        held={part.held}
        inputLabel="Add a target title"
        itemNoun="target title"
        listLabel="Your target titles"
        oneNoun="A target title"
        pluralNoun="target titles"
        cap={MAX_TARGET_TITLES}
        maxLength={MAX_TITLE_LENGTH}
        emptyText="No target titles yet"
      />
    </ProfilePart>
  )
}
