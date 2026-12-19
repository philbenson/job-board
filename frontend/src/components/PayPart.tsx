import { useState } from 'react'
import type { StoredSection } from '../api/profile.ts'
import { WholeNumberField } from './ProfileFields.tsx'
import { MAX_PAY_USD } from './profileLimits.ts'
import { ProfilePart } from './ProfilePart.tsx'
import { grouped, wholeNumberFrom } from './profileText.ts'
import { SECTION_HEADINGS } from './sectionHeadings.ts'
import { type ProfileReads, useProfilePart } from './useProfilePart.ts'

type Pay = StoredSection<'/profile/pay'>

const FLOOR = 'Lowest base pay you would take, in US dollars a year'
const ASK = 'Base pay you would ask for, in US dollars a year'

/** The lowest annual base pay the person would take, and what they ask. */
export function PayPart({ stored, reads }: { stored: Pay | null; reads: ProfileReads }) {
  const [floor, setFloor] = useState(stored === null ? '' : grouped(stored.floor_usd))
  const [ask, setAsk] = useState(stored === null ? '' : grouped(stored.ask_usd))
  const part = useProfilePart(
    '/profile/pay',
    stored,
    'Could not save your pay; your changes are still here',
    reads,
    show,
  )

  function show(section: Pay): void {
    setFloor(grouped(section.floor_usd))
    setAsk(grouped(section.ask_usd))
  }

  function sendAll(): void {
    if (part.held) {
      return
    }
    const floorUsd = wholeNumberFrom(floor, 0, MAX_PAY_USD)
    const askUsd = wholeNumberFrom(ask, 0, MAX_PAY_USD)
    const range = `a whole number from 0 to ${grouped(MAX_PAY_USD)}`
    if (floorUsd === null) {
      part.say(`The lowest base pay must be ${range}`)
    } else if (askUsd === null) {
      part.say(`The base pay you would ask for must be ${range}`)
    } else {
      part.send({ floor_usd: floorUsd, ask_usd: askUsd }, { floor_usd: FLOOR, ask_usd: ASK })
    }
  }

  return (
    <ProfilePart heading={SECTION_HEADINGS.pay} part={part} onSave={sendAll}>
      <WholeNumberField
        label={FLOOR}
        value={floor}
        held={part.held}
        onChange={(next) => {
          part.edit(() => setFloor(next))
        }}
      />
      <WholeNumberField
        label={ASK}
        value={ask}
        held={part.held}
        onChange={(next) => {
          part.edit(() => setAsk(next))
        }}
      />
    </ProfilePart>
  )
}
