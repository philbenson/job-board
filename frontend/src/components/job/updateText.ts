import { STAGE_NAMES, type Update } from '../../api/applicationUpdates.ts'
import { dayText } from '../wording/dayText.ts'

export function updateCount(count: number): string {
  return count === 1 ? '1 update' : `${count} updates`
}

export function updateText(update: Update): string {
  return `${STAGE_NAMES[update.stage]} on ${dayText(update.happened_on)}`
}
