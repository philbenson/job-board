"""The made-up people the interviewer is measured against, one module each.

Every name, employer, address and number in them is invented. Each person is
easy to get wrong in their own way; their module says how.
"""

from job_board.evaluation.people.back_end_engineer import BACK_END_ENGINEER
from job_board.evaluation.people.client_services import CLIENT_SERVICES
from job_board.evaluation.people.operations_coordinator import OPERATIONS_COORDINATOR

PEOPLE = (BACK_END_ENGINEER, OPERATIONS_COORDINATOR, CLIENT_SERVICES)
