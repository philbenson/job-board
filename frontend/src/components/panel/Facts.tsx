import { Fragment } from 'react'

/** The facts there are, on one line with a dot between each two; no line for none. */
export function Facts({ facts }: { facts: (string | false)[] }) {
  const said = facts.filter((fact) => fact !== false)
  if (said.length === 0) {
    return null
  }
  return (
    <p>
      {said.map((fact, place) => (
        <Fragment key={fact}>
          {place > 0 && ' · '}
          <span>{fact}</span>
        </Fragment>
      ))}
    </p>
  )
}
