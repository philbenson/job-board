import type { SavedSection } from '../../api/interview.ts'

/**
 * Each profile section's heading, as its part shows it and as the interview names a
 * section it saved, so the two never drift apart.
 */
export const SECTION_HEADINGS: Record<SavedSection, string> = {
  target_titles: 'Target titles',
  title_range: 'Nearby titles',
  places: 'Places',
  pay: 'Pay',
  skills: 'Skills',
  gaps: 'Gaps and trade-offs',
  deal_breakers: 'Deal-breakers',
  companies: 'Companies',
  own_rules: 'Your own rules',
}
