"""What the saver keeps of an interview: no key, and no value that runs code as it is loaded."""

import json
import pickle
import secrets
from dataclasses import dataclass
from typing import Any

import ormsgpack
import pytest
from driven_interviews import FIRST_QUESTION, GAPS, Interviewee, Run, script
from driven_interviews import engine as engine
from driven_interviews import graph as graph
from driven_interviews import interview as interview
from driven_interviews import pool as pool
from driven_interviews import sessionmaker as sessionmaker
from driven_interviews import someone as someone
from langchain_core.messages import AIMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import empty_checkpoint
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
from langgraph.checkpoint.serde.event_hooks import register_serde_event_listener
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from scripted_model import calling, scripted
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from job_board.interview.saver import STATE_TYPES, SaverPool, interview_saver

SAVER_TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")


async def saved_values(engine: AsyncEngine, who: Interviewee) -> list[Any]:
    """Every value of every column the saver keeps for this interview."""
    values: list[Any] = []
    async with engine.connect() as connection:
        for table in SAVER_TABLES:
            rows = await connection.execute(
                text(f"SELECT * FROM {table} WHERE thread_id = :thread"), {"thread": who.thread_id}
            )
            values.extend(value for row in rows for value in row)
    return values


async def test_no_saved_step_holds_the_models_key(interview: Run, engine: AsyncEngine) -> None:
    key = f"sk-ant-api03-{secrets.token_urlsafe(48)}"
    answered = f"answer-sentinel-{secrets.token_hex(8)}"
    interview.model = scripted(
        AIMessage(FIRST_QUESTION), calling(("save_gaps", GAPS)), AIMessage("Next?"), key=key
    )
    await interview.start()
    await interview.answer(f"Without Kubernetes, {answered}.")

    saved = b"".join(
        value if isinstance(value, bytes) else json.dumps(value, default=str).encode()
        for value in await saved_values(engine, interview.who)
    )
    assert answered.encode() in saved  # what the state holds is readable here
    assert key.encode() not in saved


def type_names(blob: bytes) -> set[tuple[str, str]]:
    """The module and name of every type a saved msgpack value names, at any depth."""
    named: set[tuple[str, str]] = set()

    def note(code: int, data: bytes) -> None:
        inner = ormsgpack.unpackb(data, ext_hook=note, option=ormsgpack.OPT_NON_STR_KEYS)
        if isinstance(inner, list | tuple) and len(inner) >= 2:
            named.add((inner[0], inner[1]))

    ormsgpack.unpackb(blob, ext_hook=note, option=ormsgpack.OPT_NON_STR_KEYS)
    return named


async def test_the_saved_steps_name_exactly_the_types_the_saver_reads_back(
    interview: Run, engine: AsyncEngine
) -> None:
    script(
        interview,
        AIMessage(FIRST_QUESTION),
        calling(("save_gaps", GAPS)),
        AIMessage("Next?"),
    )
    blocked: list[Any] = []
    stop_listening = register_serde_event_listener(blocked.append)
    try:
        await interview.start()
        await interview.answer("Without Kubernetes.")
        await interview.snapshot()
    finally:
        stop_listening()

    async with engine.connect() as connection:
        blobs = [
            blob
            for table in ("checkpoint_blobs", "checkpoint_writes")
            for (blob,) in await connection.execute(
                text(f"SELECT blob FROM {table} WHERE thread_id = :thread AND type = 'msgpack'"),
                {"thread": interview.who.thread_id},
            )
        ]
    named = set().union(*(type_names(blob) for blob in blobs))
    assert named == {(kind.__module__, kind.__name__) for kind in STATE_TYPES}
    assert blocked == []


BUILT: list[str] = []


@dataclass
class Planted:
    """A type no saved step names, noting each time it is built."""

    marker: str

    def __post_init__(self) -> None:
        BUILT.append(self.marker)


async def test_a_saved_value_naming_another_type_is_left_unbuilt(
    pool: SaverPool, someone: Interviewee
) -> None:
    # Written as a saver that reads any type back would write it, to this thread.
    writer = AsyncPostgresSaver(pool, serde=JsonPlusSerializer(allowed_msgpack_modules=True))
    version = writer.get_next_version(None, None)
    checkpoint = empty_checkpoint()
    checkpoint["channel_values"] = {"messages": [Planted("planted")]}
    checkpoint["channel_versions"] = {"messages": version}
    config: RunnableConfig = {"configurable": {"thread_id": someone.thread_id, "checkpoint_ns": ""}}
    written = await writer.aput(config, checkpoint, {}, {"messages": version})
    BUILT.clear()

    events: list[Any] = []
    stop_listening = register_serde_event_listener(events.append)
    try:
        loaded = await interview_saver(pool).aget_tuple(written)
    finally:
        stop_listening()
    assert loaded is not None
    assert loaded.checkpoint["channel_values"]["messages"] == [{"marker": "planted"}]
    assert BUILT == []
    assert events == [{"kind": "msgpack_blocked", "module": Planted.__module__, "name": "Planted"}]


def runs_on_load(marker: str) -> None:
    BUILT.append(marker)


class RunsOnLoad:
    """A value whose pickle calls a function when loaded, as a crafted blob would."""

    def __reduce__(self) -> tuple[Any, tuple[str]]:
        return (runs_on_load, ("unpickled",))


async def test_a_saved_value_typed_pickle_is_refused_and_never_loaded(
    pool: SaverPool, someone: Interviewee, engine: AsyncEngine
) -> None:
    writer = AsyncPostgresSaver(pool, serde=JsonPlusSerializer())
    version = writer.get_next_version(None, None)
    checkpoint = empty_checkpoint()
    checkpoint["channel_values"] = {"messages": ["kept as a blob"]}
    checkpoint["channel_versions"] = {"messages": version}
    config: RunnableConfig = {"configurable": {"thread_id": someone.thread_id, "checkpoint_ns": ""}}
    written = await writer.aput(config, checkpoint, {}, {"messages": version})
    async with engine.begin() as connection:  # the blob rewritten as a pickle
        changed = await connection.execute(
            text("UPDATE checkpoint_blobs SET type = 'pickle', blob = :blob WHERE thread_id = :t"),
            {"blob": pickle.dumps(RunsOnLoad()), "t": someone.thread_id},
        )
    assert changed.rowcount == 1
    BUILT.clear()

    with pytest.raises(NotImplementedError):
        await interview_saver(pool).aget_tuple(written)
    assert BUILT == []
