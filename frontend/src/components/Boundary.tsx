import { Component, type ReactNode, useId } from 'react'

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
export class Boundary extends Component<Props, { stopped: boolean }> {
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
 * `heading` then stays, with a sentence under it. It repeats the panel's own; a
 * panel that has none gives none.
 */
export function PanelBoundary({ heading, children }: { heading?: string; children: ReactNode }) {
  return <Boundary fallback={<Stopped heading={heading} />}>{children}</Boundary>
}

function Stopped({ heading }: { heading: string | undefined }) {
  const headingId = useId()
  const sentence = (
    <p role="alert">This part of the page stopped working. Reload the page to try again.</p>
  )
  if (heading === undefined) {
    return sentence
  }
  return (
    <section aria-labelledby={headingId}>
      <h2 id={headingId}>{heading}</h2>
      {sentence}
    </section>
  )
}
