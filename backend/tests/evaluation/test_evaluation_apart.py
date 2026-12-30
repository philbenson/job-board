"""The evaluation's shared modules load nothing of interviews, by themselves or through another, so
another part of the service can be measured with them.

Of the evaluation they load each other and no more, since most of its other modules are of
interviews without the word in their names. An import inside a function is not seen here, since
nothing calls one.
"""

import subprocess
import sys

SHARED = [
    f"job_board.evaluation.{name}" for name in ("marking", "report", "data_set", "experiment")
]
# Each prints itself, and what is loaded of interviews or else of the evaluation once it is.
LOADED = """\
import importlib, sys
for name in sys.argv[1:]:
    importlib.import_module(name)
    ours = {module for module in sys.modules if module.startswith("job_board.")} - {*sys.argv}
    print(name, *(module for module in ours if "interview" in module or "evaluation." in module))
"""


def test_the_shared_modules_load_nothing_of_interviews() -> None:
    """One process loads them in turn, so the first line that names more says who brought it in."""
    loaded = subprocess.run(
        [sys.executable, "-c", LOADED, *SHARED], capture_output=True, text=True, check=True
    )
    assert loaded.stdout.splitlines() == SHARED
