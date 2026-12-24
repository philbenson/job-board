"""Each use of a model, with Anthropic for its provider, as the tests of the real client ask it.

The uses know no provider by name, so the tests bind Anthropic here once.
"""

from job_board.evaluation.chooser import anthropic_chooser
from job_board.interview.model import anthropic_interviewer
from job_board.model_key.check import check_with_anthropic
from job_board.scoring.model import anthropic_model

__all__ = ["anthropic_chooser", "anthropic_interviewer", "anthropic_model", "check_with_anthropic"]
