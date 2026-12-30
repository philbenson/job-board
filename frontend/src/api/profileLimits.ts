// The profile's caps, longest lengths and largest numbers, each the same as the
// backend's constant of its name in profiles/sections.py, to which numberLimits.test.ts
// holds it through the API description. The backend refuses past them anyway: checking
// here too tells the person at once, in the page's own words. Lengths are in characters
// of the composed form, and are checked as an item is added: a length limit on the
// input would cut a paste short without a word.

export const MAX_TARGET_TITLES = 20
export const MAX_TITLE_LENGTH = 100
export const MAX_NEARBY_TITLES = 20
export const MAX_OFFICES = 20
export const MAX_CITY_LENGTH = 100
export const DAYS_ON_SITE = 5 // a full working week in the office
export const MAX_RELOCATE_FOR = 20
export const MAX_COMPANY_LENGTH = 100
export const MAX_PAY_USD = 10_000_000
export const MAX_SKILLS = 100
export const MAX_SKILL_LENGTH = 60
export const MAX_YEARS = 60
export const MAX_GAPS = 20 // for gaps and for trade-offs alike
export const MAX_GAP_LENGTH = 200
export const MAX_INDUSTRIES = 30
export const MAX_INDUSTRY_LENGTH = 100
export const MAX_WATCHED = 30
export const MAX_APPLIED = 50
export const MAX_RULES = 20
export const MAX_RULE_LENGTH = 300
