import type { ReactNode } from 'react'

/** A link to somebody else's page, which opens beside this one and is not told where from. */
export function OutsideLink({ to, children }: { to: string; children: ReactNode }) {
  return (
    <a href={to} target="_blank" rel="noopener noreferrer">
      {children}
    </a>
  )
}
