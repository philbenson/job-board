/**
 * Whether an address from a posting, or one that the person gave a job of theirs, may be
 * a link. The service stores only absolute http and https addresses, but the page does
 * not rely on it: another scheme, such as javascript:, would run or show something other
 * than the posting.
 */
export function isWebAddress(url: string): boolean {
  try {
    const { protocol } = new URL(url)
    return protocol === 'http:' || protocol === 'https:'
  } catch {
    return false
  }
}
