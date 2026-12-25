/**
 * Whether two texts say the same, their spaces and line breaks aside: the
 * service changes some of those in what it keeps, and the form of an accent,
 * but no word. So it is how a panel finds what it sent among what is kept.
 */
export function sameWords(one: string, other: string): boolean {
  return wordsOf(one) === wordsOf(other)
}

function wordsOf(text: string): string {
  return text.normalize('NFC').replace(/\s+/g, '')
}
