// The service's limits and scales that the page says or keeps to itself, so that a
// person hears of one before anything is sent. The profile's are in profileLimits.ts.
// numberLimits.test.ts holds each to the service's API description. No import here:
// that test reaches no code that needs the browser's types.

/** The longest company and place to look for among the leads, in characters. */
export const MAX_SEARCH_LENGTH = 100
/** The longest reason for passing on a job, in characters. */
export const MAX_REASON_LENGTH = 200
/** The longest note on an application, in characters. */
export const MAX_NOTE_LENGTH = 500
/** The longest answer to the interviewer, in characters. */
export const MAX_ANSWER_LENGTH = 4_000
/** The longest question about the leads, in characters. */
export const MAX_QUESTION_LENGTH = 500
/** The longest text of a resume, the person's own or a tailored one, in characters. */
export const MAX_RESUME_TEXT_LENGTH = 15_000
/** The longest address of a job that can be pasted, in characters. */
export const LONGEST_ADDRESS = 2048

/** The most words a person can rule out of a title. */
export const MAX_FILTER_WORDS = 50
/** The most postings filtered out that are listed, newest first. */
export const MAX_DROPPED = 100

/** The largest resume file, in bytes. */
export const MAX_RESUME_BYTES = 5 * 1024 * 1024
/** The most pages of a resume that are read. */
export const MAX_RESUME_PAGES = 50
/** How long the service waits for a resume file to arrive. */
export const LONGEST_ARRIVAL_SECONDS = 69

/** The largest weight a person can give a part of a job's rank. */
export const MAX_WEIGHT = 100

// The scales of what a job is given.
export const LOWEST_SCORE = 1
export const HIGHEST_SCORE = 5
export const HIGHEST_FIT = 100
export const HIGHEST_RANK = 100
