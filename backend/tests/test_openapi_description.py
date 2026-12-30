import json
from collections import Counter

import pytest

from job_board.openapi_description import DESCRIPTION_PATH, REWRITE_COMMAND, render


def test_the_committed_description_matches_the_app() -> None:
    committed = DESCRIPTION_PATH.read_bytes() if DESCRIPTION_PATH.exists() else None
    if committed != render().encode():
        pytest.fail(
            "backend/openapi.json does not match the app's routes and models: "
            f"run `{REWRITE_COMMAND}` from backend/ and commit the result",
            pytrace=False,
        )


def test_no_two_operations_have_one_name() -> None:
    # The description lists each operation by the name of the function that answers.
    paths = json.loads(render())["paths"]
    names = Counter(operation["summary"] for path in paths.values() for operation in path.values())

    assert [name for name, times in names.items() if times > 1] == []
