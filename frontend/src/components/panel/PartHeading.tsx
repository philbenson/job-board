import type { Ref } from 'react'
import type { Part } from './partsOfThePage.ts'

/** The heading of a part of the page. A link to it gives it focus, which a panel can too, by `ref`. */
export function PartHeading({ part, ref }: { part: Part; ref?: Ref<HTMLHeadingElement> }) {
  return (
    <h2 id={part.id} ref={ref} tabIndex={-1}>
      {part.heading}
    </h2>
  )
}
