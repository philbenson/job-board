"""The secrets a function reads from AWS Systems Manager.

Invariant: a secret is read decrypted once per cold start and held in this
process's memory alone, never in the environment, a file or the log. A refused
read is not remembered, so the next run asks again.
"""

from contextlib import closing
from functools import cache

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from job_board.functions.start import RunFailed

# A parameter store or a queue that does not answer should fail the run, not use up its time.
AWS_LIMITS = Config(connect_timeout=5, read_timeout=10, retries={"total_max_attempts": 3})


@cache
def secret(parameter: str) -> str:
    try:
        with closing(boto3.client("ssm", config=AWS_LIMITS)) as systems_manager:
            answer = systems_manager.get_parameter(Name=parameter, WithDecryption=True)
    except ClientError as error:  # its message can name the account and the role
        kind = error.response.get("Error", {}).get("Code", "refused")
    except BotoCoreError as error:
        kind = type(error).__name__
    else:
        return answer["Parameter"]["Value"]
    # Raised outside the except blocks, so that AWS's message is not chained to it.
    raise RunFailed(f"could not read the parameter {parameter}: {kind}")
