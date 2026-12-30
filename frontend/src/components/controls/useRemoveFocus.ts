import { useEffect, useRef, type RefCallback, type RefObject } from 'react'

/**
 * Keeps a keyboard where it was working in a list whose items each have a
 * Remove button, as the button that has focus goes with its item. After a
 * Remove, focus goes to the button of the item `removing` was told, or to the
 * input when that is null. When the list is replaced from outside, by a save
 * made elsewhere, it goes to the input. Otherwise the browser would drop it to the
 * top of the page.
 */
export function useRemoveFocus(items: readonly unknown[]): {
  input: RefObject<HTMLInputElement | null>
  /** The ref of the Remove button of the item with this key. */
  removeButton: (key: string) => RefCallback<HTMLButtonElement>
  /** Says, before the list changes, whose button takes focus once it has redrawn. */
  removing: (next: string | null) => void
} {
  const input = useRef<HTMLInputElement>(null)
  const buttons = useRef(new Map<string, HTMLButtonElement>())
  const next = useRef<{ key: string | null } | null>(null)
  // The button that had focus as the list was last drawn, if one did.
  const focused = useRef<HTMLButtonElement | null>(null)

  useEffect(() => {
    const target = next.current
    const last = focused.current
    next.current = null
    focused.current = null
    if (target !== null) {
      const button = target.key === null ? input.current : buttons.current.get(target.key)
      button?.focus()
    } else if (
      last !== null &&
      !last.isConnected &&
      document.activeElement === document.body
    ) {
      input.current?.focus()
    }
  }, [items])

  function removeButton(key: string): RefCallback<HTMLButtonElement> {
    return (button) => {
      if (button === null) {
        return
      }
      buttons.current.set(key, button)
      return () => {
        buttons.current.delete(key)
        // React lets go of a button before taking it off the page, so it
        // still has the focus it is about to lose.
        if (document.activeElement === button) {
          focused.current = button
        } else if (focused.current === button) {
          focused.current = null
        }
      }
    }
  }

  function removing(key: string | null): void {
    next.current = { key }
  }

  return { input, removeButton, removing }
}
