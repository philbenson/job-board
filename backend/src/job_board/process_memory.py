"""Keeping the service's own memory from the programs it starts.

A resume's PDF is read in a child process with nothing in its environment. On
Linux that alone hides little: a process may read the environment and the memory
of any other of the same user, under ``/proc``, and the service's hold the
database's address and the encryption key. Linux refuses both once a process has
said that it may not be dumped.
"""

import ctypes
import logging
import os
import sys

logger = logging.getLogger(__name__)

PR_SET_DUMPABLE = 4  # from Linux's <linux/prctl.h>


def close_own_memory() -> None:
    """On Linux, refuse this process's environment and memory to others of its user.

    It covers this process alone: a program it starts may be read again, by
    others of the user too. A refusal is logged and the service starts, since the
    child is limited in the other ways all the same.
    """
    if sys.platform != "linux":
        return
    if ctypes.CDLL(None, use_errno=True).prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) != 0:
        logger.warning(
            "the service's memory stays readable to its own user: %s",
            os.strerror(ctypes.get_errno()),
        )
