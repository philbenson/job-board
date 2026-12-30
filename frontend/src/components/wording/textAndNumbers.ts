// Whitespace and the invisible format characters, which show nothing at an
// end.
const TRIMS_AWAY = /^[\s\p{Cf}]$/u

// The separators the backend's Python counts as whitespace and `\s` does not.
const ALSO_WHITESPACE = new Set(['\u001C', '\u001D', '\u001E', '\u001F', '\u0085'])

// The embeddings, overrides and isolates: format characters the backend
// keeps at an end so as to refuse them, since dropping one would change how
// the rest of the text shows.
const DIRECTION_CONTROL = /^[\u202A-\u202E\u2066-\u2069]$/u

// The flags of England, Scotland and Wales are a black flag, then the region's code in
// tag characters and one that ends it. Tags are format characters, but these are part
// of the flag before them, so they stay at an end.
const BLACK_FLAG = '\u{1F3F4}'
const REGION_IN_TAGS = /^[\u{E0020}-\u{E007E}]+\u{E007F}/u

// A character that shows. White space does not, nor do the characters that Unicode has
// a program ignore, though it calls some of them letters, nor does the blank braille
// pattern. The backend also refuses a text of marks alone. The page sends one all the
// same: this browser may know a mark that the backend's Unicode does not have yet, and
// the backend takes that.
const SHOWS_SOMETHING = /[^\s\p{Default_Ignorable_Code_Point}\u2800]/u

function trimsAway(character: string): boolean {
  return (
    ALSO_WHITESPACE.has(character) ||
    (TRIMS_AWAY.test(character) && !DIRECTION_CONTROL.test(character))
  )
}

/**
 * The text as the backend stores it: trimmed of whitespace and invisible format
 * characters at both ends, but with a flag spelled in tags whole, then composed (NFC),
 * so a letter and its accent count as one character. Empty for one drawn as nothing,
 * which the backend refuses as blank. The backend also leaves out the marks past the
 * thirtieth in a row on one letter, which no language writes. This keeps them.
 */
export function composed(text: string): string {
  if (!SHOWS_SOMETHING.test(text)) {
    return ''
  }
  const characters = [...text]
  let start = 0
  let end = characters.length
  while (start < end && trimsAway(characters[start])) {
    start += 1
  }
  while (end > start && trimsAway(characters[end - 1])) {
    end -= 1
  }
  const kept = characters.slice(start, end).join('')
  const region = kept.endsWith(BLACK_FLAG)
    ? REGION_IN_TAGS.exec(characters.slice(end).join(''))
    : null
  return `${kept}${region?.[0] ?? ''}`.normalize('NFC')
}

/** The length the backend counts: code points, not UTF-16 units. */
export function lengthOf(text: string): number {
  return [...text].length
}

/**
 * The key two texts share when they read as one item. The backend is the
 * authority on repeats: it folds case more fully than this ("Straße" and
 * "STRASSE" are one item there, two here), may drop a repeat this check let
 * through, and the page then shows its list.
 */
export function repeatKey(text: string): string {
  return text.normalize('NFC').toLowerCase()
}

// Digits alone, or with commas that group them in thousands.
const WHOLE_NUMBER = /^(?:\d+|\d{1,3}(?:,\d{3})+)$/

/**
 * The whole number typed, or null for none in the range. A comma is dropped only where
 * it groups thousands: in many places "3,5" is three and a half, which must not be
 * stored as 35. The backend refuses a number outside the range too, but in its
 * library's words, so it is checked here for the page to say the range.
 */
export function wholeNumberFrom(typed: string, least: number, most: number): number | null {
  const trimmed = typed.trim()
  if (!WHOLE_NUMBER.test(trimmed)) {
    return null
  }
  const number = Number(trimmed.replaceAll(',', ''))
  return number >= least && number <= most ? number : null
}

/**
 * Its thousands grouped by commas, whatever the person's locale: "120,000". The boxes
 * for pay show this text and read it back by `wholeNumberFrom`, which knows no other
 * mark.
 */
export function grouped(amount: number): string {
  return amount.toLocaleString('en-US')
}
