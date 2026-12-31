import { type ReactNode, useId } from 'react'

/**
 * A list whose name is shown and is the list's own too, so a screen reader tells one
 * under a job from the next, as its matches from its gaps.
 */
export function NamedLines({ name, lines }: { name: string; lines: ReactNode[] | null }) {
  const nameId = useId()
  if (lines === null || lines.length === 0) {
    return null
  }
  return (
    <>
      <p id={nameId}>{name}</p>
      <ul aria-labelledby={nameId}>
        {/* Keyed by place: the contract does not promise lines that differ. */}
        {lines.map((line, place) => (
          <li key={place}>{line}</li>
        ))}
      </ul>
    </>
  )
}
