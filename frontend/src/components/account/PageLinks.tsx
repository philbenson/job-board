import { PAGE_PARTS } from '../panel/partsOfThePage.ts'

const LINKS_ID = 'on-this-page'

/**
 * A link to each part of the page. The parts stand one under another, and on a
 * phone a hundred leads are as long as a hundred screens. A link followed before
 * the leads have loaded can be left above its part, since they push down what
 * is below them.
 */
export function PageLinks() {
  return (
    <nav id={LINKS_ID} aria-label="On this page" tabIndex={-1} className="page-links">
      <ul>
        {Object.values(PAGE_PARTS).map(({ id, heading }) => (
          <li key={id}>
            <a href={`#${id}`}>{heading}</a>
          </li>
        ))}
      </ul>
    </nav>
  )
}

/** The way back to those links, from the end of a part that they lead to. */
export function BackToTop() {
  return (
    <p className="page-links">
      <a href={`#${LINKS_ID}`}>Back to the top</a>
    </p>
  )
}
