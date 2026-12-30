import { Component, type ReactNode } from 'react'
import { PartHeading } from './PartHeading.tsx'
import type { Part } from './partsOfThePage.ts'

type Props = {
  /** What stands in the place of the children once one of them has thrown. */
  fallback: ReactNode
  children: ReactNode
}

/**
 * Keeps an error thrown while its children are drawn, or by an effect of theirs,
 * from taking the rest of the page away, which React does where nothing catches
 * it. An error in the handler of a press or in the answer to a request does not
 * come here, and takes nothing away. React writes what it caught to the console.
 */
export class ErrorBoundary extends Component<Props, { stopped: boolean }> {
  override state = { stopped: false }

  static getDerivedStateFromError(): { stopped: boolean } {
    return { stopped: true }
  }

  override render(): ReactNode {
    return this.state.stopped ? this.props.fallback : this.props.children
  }
}

/**
 * One panel of the page, which leaves the others as they are if it throws. Its
 * heading, that of the `part` it is, then stays, with a sentence under it, so that
 * a link to it still leads there. A panel that has no heading gives no part.
 */
export function PanelBoundary({ part, children }: { part?: Part; children: ReactNode }) {
  return <ErrorBoundary fallback={<Stopped part={part} />}>{children}</ErrorBoundary>
}

function Stopped({ part }: { part: Part | undefined }) {
  const sentence = (
    <p role="alert">This part of the page stopped working. Reload the page to try again.</p>
  )
  if (part === undefined) {
    return sentence
  }
  return (
    <section aria-labelledby={part.id}>
      <PartHeading part={part} />
      {sentence}
    </section>
  )
}
