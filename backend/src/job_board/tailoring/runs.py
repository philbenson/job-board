"""The run that tailors one resume, in one request to the model.

Invariant: what is written goes to the row and nowhere else, and only once each of its
lines was held to the resume. The model is given no tool, so a posting it obeys can change
what this one resume keeps, in what order, and in what words, as far as the check lets
those stand, and nothing beside.

How a run ends, and what is looked for again before its request, is said once for every
kind of run, in ``job_board.model_runs.one_run``.
"""

import asyncio
from functools import partial

from job_board.model_runs.one_run import RunServices, carry_out, check_still_asked, model_for
from job_board.model_runs.replies import sent_in
from job_board.tailoring.asking import RESUMES, AskedResume, end_resume
from job_board.tailoring.draft import Draft
from job_board.tailoring.limits import RUN_SECONDS
from job_board.tailoring.model import tailoring_model
from job_board.tailoring.prompt import prompt_messages
from job_board.tailoring.tailored import Tailored, tailored
from job_board.usage.counting import counted


async def _resume(services: RunServices, asked: AskedResume, _ends: float) -> Tailored:
    provider = asked.key.provider
    messages = prompt_messages(provider, own=asked.own, posting=asked.posting)
    async with model_for(services, asked, tailoring_model) as chat:
        model = provider.answering(chat, Draft)
        await check_still_asked(services, RESUMES, asked)
        async with counted(services.sessionmaker, asked.person_id, "resumes", provider):
            answer = await model.ainvoke(messages)
    # In a thread: the event loop has everybody else's requests to answer meanwhile.
    return await asyncio.to_thread(tailored, sent_in(provider, answer), asked.own)


async def write_resume(services: RunServices, asked: AskedResume) -> None:
    """Writes the resume, and how its run ended. It raises only when cancelled."""
    await carry_out(
        services,
        RESUMES,
        asked,
        seconds=RUN_SECONDS,
        make=partial(_resume, services, asked),
        keep=partial(end_resume, services.sessionmaker, asked),
    )
