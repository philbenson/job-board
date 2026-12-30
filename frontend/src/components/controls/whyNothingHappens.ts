/**
 * Why a press on Save or Send does nothing for what a box holds, or '' when it
 * does: the box is empty, or its text is longer than the `most` characters that
 * the service takes. The button stays in place either way, so without this a
 * press on it would be dropped without a word.
 */
export function whyNothingHappens(does: 'save' | 'send', length: number, most: number): string {
  const nothing = `Nothing was ${does === 'save' ? 'saved' : 'sent'}: `
  if (length === 0) {
    return `${nothing}the box is empty.`
  }
  const over = length - most
  return over <= 0
    ? ''
    : `${nothing}the text is ${over.toLocaleString('en-US')} ${over === 1 ? 'character' : 'characters'} too long. Shorten it, then ${does} again.`
}
