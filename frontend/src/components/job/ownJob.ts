/**
 * Whether the person added the job themselves, so that no board says anything of it.
 * The backend names that source in table_codes.py.
 */
export function isOwnJob({ source }: { source: string }): boolean {
  return source === 'own'
}
