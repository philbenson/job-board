"""The programming languages a title or a skill may name, and the ways each is written.

Left out because the word misfires in a title: C and R, single letters that
also stand for a funding round or half of "R&D"; TS for TypeScript, since
"TS/SCI" is a security clearance; and SQL, which people use every day and
seldom list as a skill. So "C/C++" reads as C++ alone, and a title asking only
for one of these is never dropped for it.

A title is read narrowly for what it asks and widely for what the person knows,
since a job lost unseen is the worse mistake of the two.
"""

from job_board.titles import contains

# Each language as a person is told of it, with its spellings as whole words.
# Node.js and .NET are not languages, but a title naming one asks for its language.
_WRITTEN: dict[str, tuple[str, ...]] = {
    "ABAP": ("abap",),
    "C#": ("c#", "csharp"),
    "C++": ("c++", "cpp"),
    "COBOL": ("cobol",),
    "Clojure": ("clojure",),
    "Dart": ("dart",),
    "Elixir": ("elixir",),
    "Erlang": ("erlang",),
    "F#": ("f#",),
    "Fortran": ("fortran",),
    "Go": ("go", "golang"),
    "Groovy": ("groovy",),
    "Haskell": ("haskell",),
    "Java": ("java",),
    "JavaScript": ("javascript", "js"),
    "Kotlin": ("kotlin",),
    "Lua": ("lua",),
    "MATLAB": ("matlab",),
    ".NET": (".net", "dotnet", "asp.net"),
    "Node.js": ("node.js", "nodejs"),
    "Objective-C": ("objective-c",),
    "PHP": ("php",),
    "Perl": ("perl",),
    "Python": ("python", "python3"),
    "Ruby": ("ruby",),
    "Rust": ("rust",),
    "Scala": ("scala",),
    "Solidity": ("solidity",),
    "Swift": ("swift",),
    "TypeScript": ("typescript",),
}
_NAMED_BY = {spelling: name for name, spellings in _WRITTEN.items() for spelling in spellings}
SPELLINGS = tuple(_NAMED_BY)  # every way a title writes one, for the search of software work

# Knowing one of these is knowing the other, so both go by one name.
_COUNTS_AS = {"TypeScript": "JavaScript", "Node.js": "JavaScript", ".NET": "C#"}

# The words beside which it is no language: "Go to market", "Go/No-Go", and the
# SWIFT network's payments, then "Grab and Go" and "Ready to Go".
_NOT_BEFORE = {
    "go": frozenset({"to", "live", "getter", "getters", "no", "no-go"}),
    "swift": frozenset({"payment", "payments", "messaging"}),
}
_NOT_AFTER = {"go": frozenset({"and", "to", "no"})}

# Spellings read only in a skill: in a title "node" may be a part of a network.
_IN_A_SKILL = {("node",): "Node.js", ("objective", "c"): "Objective-C"}

# What is written in a language, so that whoever knows it knows the language.
_WRITTEN_IN = {
    **dict.fromkeys(("react", "react.js", "reactjs"), "JavaScript"),
    **dict.fromkeys(("angular", "angular.js", "angularjs"), "JavaScript"),
    **dict.fromkeys(("vue", "vue.js", "vuejs", "next.js", "nextjs"), "JavaScript"),
    **dict.fromkeys(("django", "flask"), "Python"),
    "rails": "Ruby",
    "spring": "Java",
    "laravel": "PHP",
}
# Every way a title or a skill writes one of those, and Node.js by its short name.
FRAMEWORKS = (*_WRITTEN_IN, "node")


def languages_in(title_words: tuple[str, ...]) -> list[str]:
    """The languages a title asks for, in order."""
    before = ("", *title_words)
    return [
        _NAMED_BY[word]
        for place, word in enumerate(title_words)
        if word in _NAMED_BY
        and before[place] not in _NOT_AFTER.get(word, ())
        and not _followed(title_words, place)
    ]


def known_from(skill_words: tuple[str, ...]) -> set[str]:
    """The languages a skill names, each by the name it counts as."""
    named = {
        _NAMED_BY[word]
        for place, word in enumerate(skill_words)
        # "Python and Go" is a skill, so what stands before a word says nothing.
        if word in _NAMED_BY and not _followed(skill_words, place)
    }
    named |= {name for spelling, name in _IN_A_SKILL.items() if contains(skill_words, spelling)}
    return {counts_as(name) for name in named}


def known_by_what_it_is_written_in(skill_words: tuple[str, ...]) -> set[str]:
    """The languages of what a skill names, such as Python's for Django, as ``known_from`` has them.

    Apart from ``known_from``, for a skill that names no language does not say
    that the others are lacking.
    """
    return {counts_as(_WRITTEN_IN[word]) for word in skill_words if word in _WRITTEN_IN}


def names_any(title_words: tuple[str, ...], known: set[str]) -> bool:
    """Whether a title holds any spelling of a known language, whatever stands beside it."""
    return any(word in _NAMED_BY and counts_as(_NAMED_BY[word]) in known for word in title_words)


def _followed(text_words: tuple[str, ...], place: int) -> bool:
    """Whether the word after this one makes it no language."""
    after = text_words[place + 1 : place + 2]
    return bool(after) and after[0] in _NOT_BEFORE.get(text_words[place], ())


def counts_as(language: str) -> str:
    """The one name shared by languages where knowing either is knowing both."""
    return _COUNTS_AS.get(language, language)
