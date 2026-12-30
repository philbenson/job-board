import { composed } from '../wording/textAndNumbers.ts'

/**
 * A text of several lines as the backend stores it: line breaks made `\n`, then
 * trimmed and composed as a profile value is. Empty for one that shows nothing. So
 * it is what to count, and how to tell a text that was sent among what is kept.
 */
export function asStored(text: string): string {
  return composed(text.replaceAll('\r\n', '\n').replaceAll('\r', '\n'))
}

/**
 * The same for the text of a resume, the person's own or a tailored one, of which
 * the backend also takes the spaces and tabs at the end of each line and every
 * blank line after the first (`resumes/text_rules.py`). It changes no other part
 * of the layout, so a line divided anew is another text.
 */
export function resumeAsStored(text: string): string {
  const lines = asStored(text).split('\n')
  const ended = lines.map((line) => line.replace(/(?<![ \t])[ \t]+$/, ''))
  return ended.join('\n').replaceAll(/\n{3,}/g, '\n\n')
}
