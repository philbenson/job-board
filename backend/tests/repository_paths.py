"""Where the repository is, for a test that reads a file of it, whatever folder the test is in."""

from pathlib import Path

TESTS = Path(__file__).resolve().parent
BACKEND = TESTS.parent
REPOSITORY = BACKEND.parent
