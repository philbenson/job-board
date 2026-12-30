"""Scripted interviewers for the made-up people, and the chooser that understands them.

A scripted interviewer asks about a topic by saying its name alone, so the
scripted chooser picks the answer of that name, and none for any other words.
"""

from collections.abc import Sequence

from langchain_core.messages import AIMessage
from scripted_model import calling

from job_board.evaluation.person import Answer, MadeUpPerson
from job_board.interview.tools import FINISH
from job_board.profiles.profile import Profile

type Reply = AIMessage | BaseException

GOODBYE = calling((FINISH, {}), text="Goodbye.")


async def by_name(question: str, answers: Sequence[Answer]) -> str | None:
    return next((answer.topic for answer in answers if answer.topic == question), None)


def asking(question: str) -> AIMessage:
    return AIMessage(question)


# The least an interview may be, since the service refuses an end before the first answer.
# It saves nothing.
SHORTEST: list[Reply] = [asking("pay"), GOODBYE]


def saving(profile: Profile, *sections: str) -> AIMessage:
    """A reply saving these sections as ``profile`` holds them."""
    document = profile.model_dump(mode="json")
    return calling(
        *(
            (
                f"save_{section}",
                {"titles": document[section]} if section == "target_titles" else document[section],
            )
            for section in sections
        )
    )


def section_of(answer: Answer) -> str | None:
    return answer.gives[0].partition(".")[0] if answer.gives else None


def good_interview(person: MadeUpPerson) -> list[Reply]:
    """Asks every topic, again after a vague answer, and each declined section, saving as told."""
    declined = [name for name, value in person.expected if value is None]
    replies: list[Reply] = []
    for answer in person.answers:
        if answer.topic == person.answers[-1].topic:
            replies += [asking(section) for section in declined]
        replies.append(asking(answer.topic))
        if answer.vague_first is not None:
            replies.append(asking(answer.topic))
        if (section := section_of(answer)) is not None:
            replies.append(saving(person.expected, section))
    return [*replies, GOODBYE]
