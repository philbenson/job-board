import { createContext, useContext, useEffect, useId } from 'react'
import { useAskBeforeLeaving } from './useAskBeforeLeaving.ts'

/**
 * What each editor beside one Save says of text typed in it and not yet in
 * its list, or null for none, in the order the editors stand on the page.
 */
export type Unadded = Map<string, UnaddedText | null>

/** The box that holds the text, and the empty one it needs, by their labels. */
type UnaddedText = { box: string; missing?: string }

/** The part an editor stands in; null where no Save asks. */
export const UnaddedContext = createContext<Unadded | null>(null)

/**
 * Tells the part this editor stands in which of its boxes holds text not
 * added, or null for none. While one does, the browser asks before the page is
 * left, since the text is nowhere else.
 */
export function useUnadded(box: string | null, missing?: string): void {
  const unadded = useContext(UnaddedContext)
  const id = useId()
  useAskBeforeLeaving(box !== null)
  useEffect(() => {
    // Set to null, never deleted, as a box empties: the map keeps the order
    // its keys were first set in, which is the page's.
    unadded?.set(id, box === null ? null : { box, missing })
  }, [unadded, id, box, missing])
  useEffect(
    () => () => {
      unadded?.delete(id)
    },
    [unadded, id],
  )
}

/** Why a Save or a Check did nothing, or null when every box is empty. */
export function unaddedSentence(unadded: Unadded, act: 'save' | 'check'): string | null {
  const held = [...unadded.values()].find((text) => text !== null)
  if (held === undefined) {
    return null
  }
  const nothing = act === 'save' ? 'Nothing was saved' : 'Nothing was checked'
  return held.missing === undefined
    ? `${nothing}: “${held.box}” holds text that is not in your list. Press Add or clear it, then ${act} again.`
    : `${nothing}: “${held.box}” is filled in but “${held.missing}” is empty. Fill in “${held.missing}” and press Add, or clear “${held.box}”, then ${act} again.`
}
