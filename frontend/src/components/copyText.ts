/** Copies the text, and resolves to whether it was. */
export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    // A browser may refuse it, or offer no clipboard to a page with no certificate.
    return false
  }
}
