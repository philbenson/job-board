import { STAGE_NAMES, type Update } from '../../api/applicationUpdates.ts'
import { dayText } from '../wording/dayText.ts'

/** How many updates, in words. */
export function updateCount(count: number): string {
  return count === 1 ? '1 update' : `${count} updates`
}

/** An update in a few words: its stage, and the day it happened. */
export function updateText(update: Update): string {
  return `${STAGE_NAMES[update.stage]} on ${dayText(update.happened_on)}`
}
