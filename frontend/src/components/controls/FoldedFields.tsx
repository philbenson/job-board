import { type ReactNode, useState } from 'react'

/**
 * The fields of a form that are filled less often, folded under a name that says what they
 * are. They are open from the start when one of them holds something, and open again at
 * each refusal of one, which `refused` counts: a person must not have to look for what is
 * wrong.
 */
export function FoldedFields({
  name,
  filled,
  refused,
  children,
}: {
  name: string
  filled: boolean
  refused: number
  children: ReactNode
}) {
  const [open, setOpen] = useState(filled)
  const [opened, setOpened] = useState(refused)
  if (refused !== opened) {
    setOpened(refused)
    setOpen(open || refused > 0)
  }
  return (
    <details
      open={open}
      onToggle={(event) => {
        setOpen(event.currentTarget.open)
      }}
    >
      <summary>{name}</summary>
      {children}
    </details>
  )
}
