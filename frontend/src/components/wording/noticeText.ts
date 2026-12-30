/**
 * What a notice line says while something else holds for longer than one edit:
 * the notice, if there is one, then `standing`, which the notice must not wipe.
 * A notice is given without its last period.
 */
export function noticeAnd(standing: string, notice: string): string {
  return notice === '' ? standing : `${notice}. ${standing}`
}
