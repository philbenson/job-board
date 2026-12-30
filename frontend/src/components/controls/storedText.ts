import { composed } from '../wording/textAndNumbers.ts'

/**
 * A text of several lines as the backend stores it, and empty for one that shows
 * nothing. Count the length of this, and compare this with a text that the backend
 * keeps: what was typed may differ from both.
 */
export function asStored(text: string): string {
  return composed(text.replaceAll('\r\n', '\n').replaceAll('\r', '\n'))
}

/**
 * The same for the text of a resume, the person's own or a tailored one, from which the
 * backend also removes the spaces and tabs at the end of each line and every blank line
 * after the first (`resumes/text_rules.py`). It changes no other part of the layout, so
 * a line divided anew is another text.
 */
export function resumeAsStored(text: string): string {
  const lines = asStored(text).split('\n')
  // The lookbehind tries a run of blanks from its first alone. Tried from each, a long
  // run inside a line would take the square of its length.
  const ended = lines.map((line) => line.replace(/(?<![ \t])[ \t]+$/, ''))
  return ended.join('\n').replaceAll(/\n{3,}/g, '\n\n')
}
