"""The check of an answer to the interviewer, by the rules in ``job_board.text.long_text``."""

from job_board.text.long_text import checked_writing

# Room for an answer that covers several sections at once, and a bound on what
# one answer adds to every later request of the interview. It counts the
# answer as stored, after its line endings change.
MAX_ANSWER_LENGTH = 4000

checked_answer = checked_writing("an answer", MAX_ANSWER_LENGTH)
