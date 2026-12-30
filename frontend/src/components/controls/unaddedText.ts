import { createContext, useContext, useEffect, useId, useState } from 'react'
import { useAskBeforeLeaving } from './useAskBeforeLeaving.ts'
import { type StatusWords, useStatusLine } from './useStatusLine.ts'

/** What the editors beside one Save tell the part they stand in. */
type Unadded = {
  /**
   * Text typed in each and not yet in its list, or null for none, in the order the
   * editors stand on the page.
   */
  boxes: Map<string, UnaddedText | null>
  /**
   * Called as an editor comes on the page, and whenever which of its boxes holds text,
   * or is still empty, changes.
   */
  changed: () => void
}

/** The box that holds the text, and the empty one it needs, by their labels. */
type UnaddedText = { box: string; missing?: string }

/** The part an editor stands in; null where no Save asks. */
export const UnaddedContext = createContext<Unadded | null>(null)

/**
 * Tells the part this editor stands in which of its boxes holds text not added, or null
 * for none. While one does, the browser asks before the page is left, since the text is
 * nowhere else.
 */
export function useUnadded(box: string | null, missing?: string): void {
  const unadded = useContext(UnaddedContext)
  const id = useId()
  useAskBeforeLeaving(box !== null)
  useEffect(() => {
    // Set to null, never deleted, as a box empties: the map keeps the order
    // its keys were first set in, which is the page's.
    unadded?.boxes.set(id, box === null ? null : { box, missing })
    unadded?.changed()
  }, [unadded, id, box, missing])
  useEffect(
    () => () => {
      unadded?.boxes.delete(id)
    },
    [unadded, id],
  )
}

/**
 * Text typed beside one Save and not added, which stops it. `unadded` is the value for
 * the context its editors stand in. `refuses` says whether the text stops a save or a
 * check, and if so has `refusal` say why, for the line under the button. The refusal
 * goes as soon as a box fills or empties, since it speaks of what the boxes held.
 */
export function useUnaddedRefusal(): {
  unadded: Unadded
  refusal: StatusWords
  refuses: (act: 'save' | 'check') => boolean
} {
  const [refusal, say] = useStatusLine()
  const [unadded] = useState<Unadded>(() => ({
    boxes: new Map(),
    changed: () => {
      say('')
    },
  }))

  function refuses(act: 'save' | 'check'): boolean {
    const held = [...unadded.boxes.values()].find((text) => text !== null)
    if (held === undefined) {
      return false
    }
    say(refusalOf(held, act))
    return true
  }

  return { unadded, refusal, refuses }
}

function refusalOf({ box, missing }: UnaddedText, act: 'save' | 'check'): string {
  const nothing = act === 'save' ? 'Nothing was saved' : 'Nothing was checked'
  return missing === undefined
    ? `${nothing}: “${box}” holds text that is not in your list. Press Add or clear it, then ${act} again.`
    : `${nothing}: “${box}” is filled in but “${missing}” is empty. Fill in “${missing}” and press Add, or clear “${box}”, then ${act} again.`
}
