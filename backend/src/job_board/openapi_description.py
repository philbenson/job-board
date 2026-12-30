"""The API's OpenAPI description, committed as the contract between the backend and the web app.

Invariant: ``backend/openapi.json`` is exactly what ``render()`` returns for the
current routes and models. A test compares the two, and the web app's request
and response types are generated from the file.

    uv run python -m job_board.openapi_description    # from backend/
"""

import json
from pathlib import Path

from job_board.app import create_app
from job_board.settings import Settings

DESCRIPTION_PATH = Path(__file__).resolve().parents[2] / "openapi.json"
REWRITE_COMMAND = "uv run python -m job_board.openapi_description"


def render() -> str:
    """The description as the committed file holds it.

    The settings are built without validation or the environment, so it needs no
    database and no real setting. A required setting read while the app is built
    fails here. The others have their defaults, so no route may be registered on a
    setting's value: the description would not show it.
    """
    app = create_app(Settings.model_construct())
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"


def main() -> None:
    DESCRIPTION_PATH.write_bytes(render().encode())  # bytes, so no platform rewrites the newlines


if __name__ == "__main__":
    main()
