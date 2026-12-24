"""Each use of the model bound to Anthropic, for the tests that send its requests to a local server.

A test that uses one of these says nothing of which provider a key is of: that is held by
``test_a_keys_own_provider.py``.
"""

from functools import partial

from job_board.briefs.model import brief_model
from job_board.evaluation.chooser import model_chooser
from job_board.interview.model import interview_model
from job_board.interview.prompt import system_message as system_message_for
from job_board.model_key.check import check_key
from job_board.providers.anthropic import ANTHROPIC
from job_board.questions.model import question_model
from job_board.scoring.graph import rate as rate_for
from job_board.scoring.model import rating_model
from job_board.scoring.prompt import prompt_messages as prompt_messages_for
from job_board.tailoring.model import tailoring_model

anthropic_answerer = partial(question_model, ANTHROPIC)
anthropic_brief_writer = partial(brief_model, ANTHROPIC)
anthropic_chooser = partial(model_chooser, ANTHROPIC)
anthropic_interviewer = partial(interview_model, ANTHROPIC)
anthropic_model = partial(rating_model, ANTHROPIC)
anthropic_resume_tailor = partial(tailoring_model, ANTHROPIC)
check_with_anthropic = partial(check_key, ANTHROPIC)
prompt_messages = partial(prompt_messages_for, ANTHROPIC)
rate = partial(rate_for, ANTHROPIC)
system_message = partial(system_message_for, ANTHROPIC)
