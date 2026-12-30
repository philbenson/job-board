import { useState } from 'react'
import { holdsShown, type StoredSection } from '../../api/profile.ts'
import { MAX_SKILL_LENGTH, MAX_SKILLS, MAX_YEARS } from '../../api/profileLimits.ts'
import { PairsEditor } from '../controls/PairsEditor.tsx'
import { SECTION_HEADINGS } from '../wording/sectionHeadings.ts'
import { lengthOf, repeatKey, wholeNumberFrom } from '../wording/textAndNumbers.ts'
import { ProfilePart } from './ProfilePart.tsx'
import { type ProfileReads, useProfilePart } from './useProfilePart.ts'

type Skill = StoredSection<'/profile/skills'>['skills'][number]

// The backend stores under a year as 0 years.
function skillShown({ name, years }: Skill): string {
  const often = years === 0 ? 'under a year' : `${years} ${years === 1 ? 'year' : 'years'}`
  return `${name}, ${often}`
}

/** Each skill the person has, with the whole years they have used it. */
export function SkillsPart({
  stored,
  reads,
}: {
  stored: StoredSection<'/profile/skills'> | null
  reads: ProfileReads
}) {
  const [skills, setSkills] = useState(stored?.skills ?? [])
  const part = useProfilePart(
    '/profile/skills',
    stored,
    'Could not save your skills; your changes are still here',
    reads,
    (section) => {
      setSkills(section?.skills ?? [])
    },
    (section) => holdsShown({ skills: section?.skills ?? [] }, { skills }),
  )

  return (
    <ProfilePart
      heading={SECTION_HEADINGS.skills}
      part={part}
      onSave={() => {
        part.send({ skills }, { skills: skills.map((skill) => skill.name) })
      }}
    >
      <PairsEditor
        legend="Your skills and years with each"
        listLabel="Your skills"
        items={skills}
        onChange={(next) => {
          part.edit(() => setSkills(next))
        }}
        onNotice={part.say}
        held={part.held}
        firstLabel="Skill"
        itemNoun="skill"
        second={{ kind: 'number', label: 'Years' }}
        itemFrom={(name, typedYears) => {
          if (lengthOf(name) > MAX_SKILL_LENGTH) {
            return { notice: `A skill can be at most ${MAX_SKILL_LENGTH} characters: ${name}` }
          }
          const years = wholeNumberFrom(typedYears, 0, MAX_YEARS)
          if (years === null) {
            return { notice: `Years must be a whole number from 0 to ${MAX_YEARS}` }
          }
          return { item: { name, years } }
        }}
        keyOf={(skill) => repeatKey(skill.name)}
        nameOf={(skill) => skill.name}
        shownAs={skillShown}
        cap={MAX_SKILLS}
        pluralNoun="skills"
      />
    </ProfilePart>
  )
}
