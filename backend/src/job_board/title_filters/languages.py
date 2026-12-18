"""The programming languages a title or a skill may name, and the ways each is written.

Left out because the word misfires in a title: C and R, single letters that
also stand for a funding round or half of "R&D"; TS for TypeScript, since
"TS/SCI" is a security clearance; and SQL, which people use every day and
seldom list as a skill. So "C/C++" reads as C++ alone, and a title asking only
for one of these is never dropped for it.
"""

# Each language as a person is told of it, with its spellings as whole words.
# Node.js and .NET are not languages, but a title naming one asks for its language.
_SPELLINGS: dict[str, tuple[str, ...]] = {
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
_NAMED_BY = {spelling: name for name, spellings in _SPELLINGS.items() for spelling in spellings}

# Knowing one of these is knowing the other, so both go by one name.
_COUNTS_AS = {"TypeScript": "JavaScript", "Node.js": "JavaScript", ".NET": "C#"}

# The word after which it is no language: "Go to market", and the SWIFT network's payments.
_NOT_BEFORE = {
    "go": frozenset({"to", "live", "getter", "getters"}),
    "swift": frozenset({"payment", "payments", "messaging"}),
}


def languages_in(text_words: tuple[str, ...]) -> list[str]:
    """The languages these words name, in order."""
    followers = (*text_words[1:], "")
    return [
        _NAMED_BY[word]
        for word, follower in zip(text_words, followers, strict=False)
        if word in _NAMED_BY and follower not in _NOT_BEFORE.get(word, ())
    ]


def counts_as(language: str) -> str:
    """The one name shared by languages where knowing either is knowing both."""
    return _COUNTS_AS.get(language, language)
