"""A function's settings, checked as the commands check theirs.

Each ``..._PARAMETER`` variable names an encrypted parameter; its value is held
to the rules of the setting it stands for, and nothing is read from a ``.env``
file.
"""

from pydantic import ValidationError
from sqlalchemy import URL

from job_board.functions.database import encrypted
from job_board.functions.parameters import secret
from job_board.functions.start import RunFailed, setting
from job_board.settings import DatabaseSettings, ScoringSettings

DATABASE_PARAMETER = "DATABASE_URL_PARAMETER"
KEY_PARAMETER = "MODEL_KEY_ENCRYPTION_KEY_PARAMETER"


def _refusal(error: ValidationError, parameters: dict[str, str]) -> RunFailed:
    """Each refused value by its parameter; the messages never repeat one: hide_input_in_errors."""
    problems = [
        f"the parameter {parameters[str(problem['loc'][0])]}: {problem['msg']}"
        for problem in error.errors()
    ]
    return RunFailed("; ".join(problems))


def database_address() -> URL:
    parameter = setting(DATABASE_PARAMETER)
    try:
        settings = DatabaseSettings(database_url=secret(parameter), _env_file=None)
    except ValidationError as error:
        raise _refusal(error, {"database_url": parameter}) from None
    return encrypted(settings.database_url.get_secret_value(), parameter)


def database_address_and_service_key() -> tuple[URL, bytes]:
    database, key = setting(DATABASE_PARAMETER), setting(KEY_PARAMETER)
    try:
        settings = ScoringSettings(
            database_url=secret(database), model_key_encryption_key=secret(key), _env_file=None
        )
    except ValidationError as error:
        raise _refusal(error, {"database_url": database, "model_key_encryption_key": key}) from None
    address = encrypted(settings.database_url.get_secret_value(), database)
    return address, settings.model_key_encryption_key.get_secret_value()
