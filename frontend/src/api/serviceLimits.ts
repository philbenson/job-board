// The service's limits and scales that the page tells a person of, or holds them to,
// before anything is sent. The profile's are in profileLimits.ts. Lengths are in
// characters. numberLimits.test.ts holds each to the service's API description. Import
// nothing here: that test is type-checked without the browser's types, and so is every
// file it reaches.

/** The longest company and place to look for among the leads. */
export const MAX_SEARCH_LENGTH = 100
export const MAX_REASON_LENGTH = 200
export const MAX_NOTE_LENGTH = 500
export const MAX_ANSWER_LENGTH = 4_000
export const MAX_QUESTION_LENGTH = 500
/**
 * The title, company, place and line about pay of a job that the person adds, each name in a
 * note beside a job, and the title of a document beside one.
 */
export const MAX_JOB_DETAIL_LENGTH = 300
/** The text of the posting of such a job. */
export const MAX_JOB_TEXT_LENGTH = 24_000
/** For the person's own text and for a tailored one. */
export const MAX_RESUME_TEXT_LENGTH = 15_000
export const LONGEST_ADDRESS = 2048
/** The text of the note beside a job. */
export const MAX_JOB_NOTE_LENGTH = 10_000
/** Why a job is still being weighed, and the technologies noted beside it, each. */
export const MAX_NOTE_LINE_LENGTH = 500
/** What is said about a document beside a job, and its text. */
export const MAX_DOCUMENT_ABOUT_LENGTH = 1_000
export const MAX_DOCUMENT_LENGTH = 60_000
export const MAX_FURTHER_LINKS = 10
/** The most people that a rating, or answers that a form, can be said to have. */
export const MAX_COUNT = 100_000_000
/** Of how a company is rated as a place to work. The lowest is 0. */
export const HIGHEST_WORKPLACE_RATING = 5

export const MAX_FILTER_WORDS = 50
/** The most postings filtered out that are listed, newest first. */
export const MAX_DROPPED = 100

export const MAX_RESUME_BYTES = 5 * 1024 * 1024
/** The most pages of a resume that are read. */
export const MAX_RESUME_PAGES = 50
/** How long the service waits for a resume file to arrive. */
export const LONGEST_ARRIVAL_SECONDS = 69

export const MAX_WEIGHT = 100

export const LOWEST_SCORE = 1
export const HIGHEST_SCORE = 5
export const HIGHEST_FIT = 100
export const HIGHEST_RANK = 100
