"""What AWS gives a function, on this machine: its environment, its parameters and a queue.

Moto's server answers for Systems Manager and the queue, at the address in ``AWS_ENDPOINT_URL``.
Nothing reads this machine's own AWS settings.
"""

import asyncio
import logging
import secrets
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path

import boto3
import pytest

from job_board.functions.parameters import secret
from job_board.logging_setup import LOGGER_NAME

NEVER_READ = "postgresql://never:read@db.example.com/never"


@dataclass(frozen=True)
class Surroundings:
    environment: pytest.MonkeyPatch
    queue_url: str

    def keep(self, variable: str, value: str) -> str:
        """Store an encrypted parameter, name it in ``variable``, and give its name."""
        name = f"/example/{secrets.token_hex(8)}"
        with closing(boto3.client("ssm")) as client:
            client.put_parameter(Name=name, Value=value, Type="SecureString")
        self.environment.setenv(variable, name)
        return name

    def queued(self) -> list[str]:
        """Every message's body in the queue, which does not promise their order."""
        bodies: list[str] = []
        with closing(boto3.client("sqs")) as client:
            while messages := client.receive_message(
                QueueUrl=self.queue_url, MaxNumberOfMessages=10
            ).get("Messages"):
                bodies += [message["Body"] for message in messages]
        return bodies


@contextmanager
def lambda_surroundings(aws_address: str, nowhere: Path) -> Iterator[Surroundings]:
    """A new execution environment: no parameter read yet, AWS's own variables set, and two
    of the command's settings holding values that lead nowhere.
    """
    # Each handler sets the levels of these as it starts, which would last into later tests.
    loggers = [logging.getLogger(), logging.getLogger(LOGGER_NAME)]
    levels = [logger.level for logger in loggers]
    with pytest.MonkeyPatch.context() as patch:
        for name, value in {
            "AWS_ENDPOINT_URL": aws_address,
            "AWS_DEFAULT_REGION": "us-east-1",
            "AWS_REGION": "us-east-1",
            "AWS_ACCESS_KEY_ID": "local",
            "AWS_SECRET_ACCESS_KEY": "local-secret",
            "AWS_CONFIG_FILE": str(nowhere / "none"),
            "AWS_SHARED_CREDENTIALS_FILE": str(nowhere / "none"),
            # A function that read these would be reading the command's settings.
            "DATABASE_URL": NEVER_READ,
            "MODEL_KEY_ENCRYPTION_KEY": "never read",
        }.items():
            patch.setenv(name, value)
        for name in ("AWS_PROFILE", "AWS_SESSION_TOKEN"):
            patch.delenv(name, raising=False)
        patch.setattr(boto3, "DEFAULT_SESSION", None)  # one made earlier kept its own settings
        with closing(boto3.client("sqs")) as client:
            queue_url = client.create_queue(QueueName=f"scoring-{secrets.token_hex(6)}")["QueueUrl"]
        secret.cache_clear()
        try:
            yield Surroundings(patch, queue_url)
        finally:
            secret.cache_clear()
            for logger, level in zip(loggers, levels, strict=True):
                logger.setLevel(level)


async def off_the_loop(run: Callable[[], None]) -> None:
    """Run a handler in a thread with no event loop, as Lambda's main thread has none."""
    await asyncio.to_thread(run)
