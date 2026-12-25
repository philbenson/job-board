"""What is recorded on a key its provider stopped accepting, by whatever asked
a model on it.

``rejected``: the key no longer signs in. ``not-permitted``: it can no longer
use the model this app asks for with its provider. ``no-credit``: its account
has run out of credit. Saving a key clears the failure.
"""

from typing import Literal

KeyFailure = Literal["rejected", "not-permitted", "no-credit"]
