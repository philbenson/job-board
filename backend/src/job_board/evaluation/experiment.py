"""One LangSmith experiment: every row of a data set measured once, its marks beside its trace.

Invariant: tracing is on only inside this call, for the work of ``measure``,
and goes to the client passed in. No variable that turns tracing on for the
whole process is read or set, so nothing else the process does is traced.

LangSmith's own runner also describes the experiment by this machine: the
platform and Python version, and, run from a git checkout, the remote's
address, the branch, and the last commit with its author's name and email
address. In langsmith 0.14.17 it takes no setting that leaves them out. It
asks the git command, so ``GIT_DIR=/dev/null`` in the environment leaves out all
that comes from the checkout.
"""

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from langsmith import Client, aevaluate
from langsmith.schemas import FeedbackSourceType

from job_board.evaluation.data_set import NAME
from job_board.evaluation.report import Case


@dataclass(frozen=True)
class Measured:
    """A case's marks, and what was found, as plain JSON to read beside what was expected."""

    case: Case
    found: Mapping[str, Any]


# Measures the row of this name. Only the name comes from LangSmith.
type Measure = Callable[[str], Awaitable[Measured]]


def feedback(case: Case) -> dict[str, float | int | str]:
    """What is recorded against the case: its marks, and each measure under its own name."""
    return {
        "fields_right": case.marks.share_right,
        "guesses": case.marks.count("guess"),
        "early_guesses": len(case.marks.early),
        **case.measures,
    }


async def run_experiment(
    client: Client, data_set: str, measure: Measure, *, prefix: str, metadata: dict[str, Any]
) -> None:
    """Measures each row in turn and records its marks as feedback on its trace.

    What LangSmith does not take of the traces and marks, the client reports to
    its ``tracing_error_callback`` from another thread, by the time this returns,
    or raises here. A row whose ``measure`` raises is kept in LangSmith as an error, with no
    marks, and the next row goes on; LangSmith's own log line says why.
    """
    cases: dict[str, Case] = {}

    async def target(inputs: dict[str, Any]) -> dict[str, Any]:
        measured = await measure(inputs[NAME])
        cases[measured.case.name] = measured.case
        return dict(measured.found)

    def record(run_id: Any, trace_id: Any, start_time: Any, name: str) -> None:
        for key, value in feedback(cases[name]).items():
            client.create_feedback(
                run_id,
                key,
                trace_id=trace_id,
                session_id=results.experiment_id,
                start_time=start_time,
                feedback_source_type=FeedbackSourceType.MODEL,
                score=None if isinstance(value, str) else value,
                value=value if isinstance(value, str) else None,
            )

    results = await aevaluate(
        target,
        data=data_set,
        client=client,
        experiment_prefix=prefix,
        metadata=metadata,
        max_concurrency=0,  # one at a time, as one key's rate limit is shared by every row
        blocking=False,
    )
    # The rows are measured in a task of the runner's own. It is stopped, and waited
    # for, when this call is cut short, or ``measure`` would run on without its caller.
    runner = asyncio.create_task(results.wait())
    try:
        # Recorded here and not by an evaluator of LangSmith's: in langsmith
        # 0.14.17 its feedback goes out from threads nothing waits for, so a
        # command that ends can lose it.
        async for row in results:
            name = (row["example"].inputs or {}).get(NAME)
            if name in cases:
                run = row["run"]
                await asyncio.to_thread(record, run.id, run.trace_id, run.start_time, name)
    finally:
        runner.cancel()
        await asyncio.gather(runner, return_exceptions=True)
    await asyncio.to_thread(client.flush)
