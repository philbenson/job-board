import type { InterviewBody, MissingItem } from '../../api/interview.ts'

// What the interview's panel says of reading it, and of a start, an answer, a retry
// and a delete. Why a turn failed is said by `failureSentence`, in
// `wording/modelFailures.ts`.

export const LOADING = 'Loading your interview…'
export const NOT_LOADED = 'Could not load your interview.'
export const TAKING_TURN = 'The interviewer is taking its turn…'
const REPLIED = 'The interviewer replied.'
const ENDED = 'The interview has ended.'
export const NOT_STARTED = 'Could not start the interview. Try again.'
export const START_UNSURE =
  'Could not tell whether the interview started. Try again: it is safe to press twice.'
export const NOT_SENT = 'Could not send your answer. Try again.'
export const SEND_UNSURE =
  'Could not tell whether your answer was sent. Send it again: it is safe to press twice.'
export const GONE_ON = 'Your answer was not sent, and the interview has gone on since.'
export const NOT_RETRIED = 'Could not try the turn again. Try again.'
export const RETRY_UNSURE = 'Could not tell whether the turn was tried again. Try again.'
export const NOT_DELETED = 'Could not delete the conversation. Try again.'
export const DELETE_UNSURE =
  'Could not tell whether the conversation was deleted. Try again: it is safe to press twice.'
export const CONFIRM = 'Delete this conversation? Your profile keeps what the interview saved.'
export const NO_INTERVIEW = 'No interview started.'
export const KEPT = 'Your profile holds what it saved, and you can edit it at any time.'

export const INTRODUCTION =
  'The interviewer reads your resume’s text, asks you one question at a time, and saves what it learns into your profile beside it.'

export const MISSING_LINES: Record<MissingItem, string> = {
  'working-key': 'Save a working key above first',
  'checked-resume-text': 'Check your resume’s text above first',
}

/** What the status line says while a request the person made is out. */
export type Busy = 'starting' | 'answering' | 'retrying' | 'deleting'

export const BUSY_LINES: Record<Busy, string> = {
  starting: 'Starting the interview…',
  answering: 'Sending your answer…',
  retrying: 'Trying the turn again…',
  deleting: 'Deleting the conversation…',
}

/** How a turn ended: '' for one that failed, as the alert line says why, and for any other status. */
export function endOfTurn({ status }: InterviewBody): string {
  if (status === 'waiting') {
    return REPLIED
  }
  return status === 'finished' || status === 'stopped' ? ENDED : ''
}
