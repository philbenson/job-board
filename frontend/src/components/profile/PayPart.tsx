import { useState } from 'react'
import type { StoredSection } from '../../api/profile.ts'
import { MAX_PAY_USD } from '../../api/profileLimits.ts'
import { WholeNumberField } from '../controls/ProfileFields.tsx'
import { SECTION_HEADINGS } from '../wording/sectionHeadings.ts'
import { grouped, wholeNumberFrom } from '../wording/textAndNumbers.ts'
import { ProfilePart } from './ProfilePart.tsx'
import { type ProfileReads, useProfilePart } from './useProfilePart.ts'

type Pay = StoredSection<'/profile/pay'>

const FLOOR = 'Lowest base pay you would take, in US dollars a year'
const ASK = 'Base pay you would ask for, in US dollars a year'

function shownPay(amount: number | undefined): string {
  return amount === undefined ? '' : grouped(amount)
}

// Whether a box's text is the amount, however its thousands are grouped, or is
// blank for none.
function isAmount(typed: string, amount: number | undefined): boolean {
  return amount === undefined
    ? typed.trim() === ''
    : wholeNumberFrom(typed, 0, MAX_PAY_USD) === amount
}

/** The lowest annual base pay the person would take, and what they ask. */
export function PayPart({ stored, reads }: { stored: Pay | null; reads: ProfileReads }) {
  const [floor, setFloor] = useState(shownPay(stored?.floor_usd))
  const [ask, setAsk] = useState(shownPay(stored?.ask_usd))
  const part = useProfilePart(
    '/profile/pay',
    stored,
    'Could not save your pay; your changes are still here',
    reads,
    show,
    shows,
  )

  function show(section: Pay | null): void {
    setFloor(shownPay(section?.floor_usd))
    setAsk(shownPay(section?.ask_usd))
  }

  function sendAll(): void {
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

  function shows(section: Pay | null): boolean {
    return isAmount(floor, section?.floor_usd) && isAmount(ask, section?.ask_usd)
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
