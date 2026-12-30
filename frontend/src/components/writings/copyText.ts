/** Resolves to whether the text was copied. */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    // A browser may refuse it, or offer no clipboard to a page with no certificate.
    return false
  }
}
