"""Why nothing more is asked on a saved key, as the last request on it found.

``rejected``: the key no longer signs in. ``not-permitted``: it can no longer
use the model this app asks for with its provider. ``no-credit``: its account
has run out of credit. Saving a key clears the failure.
"""

from typing import Literal

KeyFailure = Literal["rejected", "not-permitted", "no-credit"]
