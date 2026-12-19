"""Playing a made-up person: hearing a question and saying one of their own lines.

Invariant: every word the interviewer hears is the person's script. Whoever
picks the answer, a model in a live run, gives only a topic's name, and a name
the script does not hold is an error.
"""

from collections.abc import Awaitable, Callable, Sequence

from job_board.evaluation.person import Answer, MadeUpPerson

# Reads a question and names the topic that answers it, or None when none does.
type Chooser = Callable[[str, Sequence[Answer]], Awaitable[str | None]]


class NoChoice(Exception):
    """Nobody picked an answer: the reply named no topic of the script, or was cut short.

    It carries none of the reply.
    """


class Player:
    """One person through one interview, who remembers which topics came up.

    ``given`` holds the profile fields their answers have given so far. A vague
    first answer gives none.
    """

    def __init__(self, person: MadeUpPerson, choose: Chooser) -> None:
        self._person = person
        self._choose = choose
        self._answers = {answer.topic: answer for answer in person.answers}
        self._asked: set[str] = set()
        self._last: str | None = None
        self.given: set[str] = set()

    def _say(self, topic: str | None) -> str:
        self._last = topic
        if topic is None:
            return self._person.declines
        answer = self._answers[topic]
        first_time = topic not in self._asked
        self._asked.add(topic)
        if first_time and answer.vague_first is not None:
            return answer.vague_first
        self.given.update(answer.gives)
        return answer.says

    async def answer(self, question: str) -> str:
        """What the person says to ``question``; raises NoChoice when nobody picked."""
        topic = await self._choose(question, self._person.answers)
        if topic is not None and topic not in self._answers:
            raise NoChoice
        return self._say(topic)

    def say_again(self) -> str:
        """The last answer once more, or the precise one when the last was vague."""
        return self._say(self._last)
