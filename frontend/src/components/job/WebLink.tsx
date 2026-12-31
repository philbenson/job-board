import type { ReactNode } from 'react'
import { OutsideLink } from '../controls/OutsideLink.tsx'
import { isWebAddress } from './webAddress.ts'

/** A link to an address that somebody gave, or its words alone where that is none. */
export function WebLink({ to, children }: { to: string; children: ReactNode }) {
  return isWebAddress(to) ? <OutsideLink to={to}>{children}</OutsideLink> : children
}
