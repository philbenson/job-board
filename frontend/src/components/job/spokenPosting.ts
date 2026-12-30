/**
 * A posting in a button's name. Title, company and place: one company may list
 * a title in several places, and a screen reader's list of buttons shows
 * nothing but their names.
 */
export function spokenPosting(posting: {
  title: string
  company: string
  location: string | null
}): string {
  return [posting.title, posting.company, posting.location].filter(Boolean).join(', ')
}
