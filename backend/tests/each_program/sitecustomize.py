"""Puts a Python program that a test starts behind the tests' guard.

Python runs a file of this name as it starts, from any folder of ``PYTHONPATH``,
where ``conftest.py`` puts this one.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from only_this_computer import refuse_every_other_computer

del sys.path[0]  # so the program finds no module of the tests by accident

refuse_every_other_computer()
