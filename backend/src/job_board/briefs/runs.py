"""The run that writes one brief, in one request to the model.

Invariant: what is written goes to the row and nowhere else. The model is given no tool,
so a posting it obeys can change the words of one person's brief and nothing beside.

How a run ends, and what is looked for again before its request, is said once for every
kind of run, in ``job_board.on_request.runs``.
"""

from functools import partial

from job_board.briefs.asking import BRIEFS, AskedBrief, end_brief
from job_board.briefs.brief import Brief, checked
from job_board.briefs.draft import Draft, draft_in
from job_board.briefs.limits import RUN_SECONDS
from job_board.briefs.model import brief_model
from job_board.briefs.prompt import prompt_messages
from job_board.on_request.runs import RunServices, carry_out, check_still_asked, model_for
from job_board.usage.counting import counted


async def _brief(services: RunServices, asked: AskedBrief, _ends: float) -> Brief:
    provider = asked.key.provider
    model = provider.answering(model_for(services, asked, brief_model), Draft)
    messages = prompt_messages(
        provider, posting=asked.posting, profile=asked.profile, resume=asked.resume
    )
    await check_still_asked(services, BRIEFS, asked)
    async with counted(services.sessionmaker, asked.person_id, "briefs", provider):
        answer = await model.ainvoke(messages)
    draft = draft_in(provider, answer)
    return checked(draft, resume=asked.resume, own_lines=asked.own_lines)


async def write_brief(services: RunServices, asked: AskedBrief) -> None:
    """Writes the brief, and how its run ended. It raises only when cancelled."""
    await carry_out(
        services,
        BRIEFS,
        asked,
        seconds=RUN_SECONDS,
        make=partial(_brief, services, asked),
        keep=partial(end_brief, services.sessionmaker, asked),
    )
