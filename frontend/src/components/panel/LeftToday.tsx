import { useEffect, useState } from 'react'
import type { WritingStanding } from '../../api/writings.ts'
import { timeText } from '../wording/timeText.ts'
import { whenVisible } from './whenVisible.ts'

/** How many more the person may ask for, over all their jobs. */
export type Left = Pick<WritingStanding, 'left' | 'a_day' | 'next_at'>

/**
 * How many more a person may ask for today, or from when they can ask for the
 * next. Once that time has come the line says so by itself, as the service would
 * take another then. `many` is what more than one are called, and `ask` how one
 * is asked for: a question is asked, a brief asked for.
 */
export function LeftToday({
  left: { left, a_day, next_at },
  many,
  ask,
}: {
  left: Left
  many: string
  ask: 'ask' | 'ask for'
}) {
  const [now, setNow] = useState(() => Date.now())
  const next = next_at === null ? null : Date.parse(next_at)
  useEffect(() => {
    if (next === null) {
      return
    }
    const look = (): void => {
      setNow(Date.now())
    }
    const timer = setTimeout(look, next - Date.now())
    // No timer runs while the computer sleeps.
    const stopWatching = whenVisible(look)
    return () => {
      clearTimeout(timer)
      stopWatching()
    }
  }, [next])

  const asked = ask === 'ask' ? 'asked' : 'asked for'
  if (next === null) {
    return `${left} of ${a_day} ${many} left. Each comes back 24 hours after you ${asked} it.`
  }
  return next <= now
    ? `You can ${ask} the next one now.`
    : `You have ${asked} ${a_day} ${many} in the last 24 hours, the most you can. You can ${ask} the next from ${timeText(new Date(next))}.`
}
