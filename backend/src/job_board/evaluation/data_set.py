"""A LangSmith data set kept the same as the rows in this repository's files.

Invariant: after ``update_data_set`` the data set holds the files' rows and no
others. An example edited or added by hand in LangSmith is put back or removed:
the files are the source. Each example carries its row's name among its
inputs, and a row that has not changed is not sent again.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from langsmith import Client

NAME = "name"  # the input that says which row an example is


@dataclass(frozen=True)
class Row:
    """One case: what goes in, and what should come out, both plain JSON."""

    name: str
    inputs: Mapping[str, Any]
    expected: Mapping[str, Any]

    def example(self) -> dict[str, Any]:
        return {"inputs": {NAME: self.name, **self.inputs}, "outputs": dict(self.expected)}


def update_data_set(client: Client, name: str, description: str, rows: Sequence[Row]) -> None:
    """Makes the data set ``name`` when there is none, then makes its examples match ``rows``."""
    if client.has_dataset(dataset_name=name):
        data_set = client.read_dataset(dataset_name=name)
    else:
        data_set = client.create_dataset(name, description=description)
    wanted = {row.name: row.example() for row in rows}
    changed, stale = [], []
    for held in client.list_examples(dataset_id=data_set.id):
        # Popped, so a second example of the same name is stale.
        example = wanted.pop(str((held.inputs or {}).get(NAME)), None)
        if example is None:
            stale.append(held.id)
        elif example != {"inputs": held.inputs, "outputs": held.outputs}:
            changed.append({"id": held.id, **example})
    if stale:
        client.delete_examples(stale)
    if changed:
        client.update_examples(dataset_id=data_set.id, updates=changed)
    if wanted:
        made = [
            {"inputs": example["inputs"], "reference_outputs": example["outputs"]}
            for example in wanted.values()
        ]
        client.create_examples(dataset_id=data_set.id, examples=made)
