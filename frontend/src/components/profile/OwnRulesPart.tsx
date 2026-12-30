import { useState } from 'react'
import { holdsShown, type StoredSection } from '../../api/profile.ts'
import { MAX_RULE_LENGTH, MAX_RULES } from '../../api/profileLimits.ts'
import { TextListEditor } from '../controls/TextListEditor.tsx'
import { SECTION_HEADINGS } from '../wording/sectionHeadings.ts'
import { ProfilePart } from './ProfilePart.tsx'
import { type ProfileReads, useProfilePart } from './useProfilePart.ts'

/** Rules of the person's own, in their words, for each posting. */
export function OwnRulesPart({
  stored,
  reads,
}: {
  stored: StoredSection<'/profile/own-rules'> | null
  reads: ProfileReads
}) {
  const [rules, setRules] = useState(stored?.rules ?? [])
  const part = useProfilePart(
    '/profile/own-rules',
    stored,
    'Could not save your own rules; your changes are still here',
    reads,
    (section) => {
      setRules(section?.rules ?? [])
    },
    (section) => holdsShown({ rules: section?.rules ?? [] }, { rules }),
  )

  return (
    <ProfilePart
      heading={SECTION_HEADINGS.own_rules}
      part={part}
      onSave={() => {
        part.send({ rules }, { rules })
      }}
    >
      <TextListEditor
        items={rules}
        onChange={(next) => {
          part.edit(() => setRules(next))
        }}
        onNotice={part.say}
        held={part.held}
        inputLabel="Add a rule"
        itemNoun="rule"
        listLabel="Your rules"
        oneNoun="A rule"
        pluralNoun="rules"
        cap={MAX_RULES}
        maxLength={MAX_RULE_LENGTH}
      />
    </ProfilePart>
  )
}
