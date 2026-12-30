import re
from pathlib import Path

import pytest

from job_board.links.addresses import (
    BOARD,
    LONGEST_ADDRESS,
    AddressRefused,
    PostingAddress,
    RefusalReason,
    read_address,
)
from job_board.table_codes import LinkSource

LEVER_ID = "0f8fad5b-d9cb-469f-a165-70867728950e"
ASHBY_ID = "7c9e6679-7425-40de-944b-e07fc1f90ae7"
# An invented name and password, as an address carries them before its host. Kept
# apart from the host because the two together read as an email address.
SIGNED_IN = "someone:secret@"
REPOSITORY = Path(__file__).resolve().parents[2]


def refusal(pasted: str) -> RefusalReason:
    with pytest.raises(AddressRefused) as refused:
        read_address(pasted)
    return refused.value.reason


@pytest.mark.parametrize(
    ("pasted", "source", "board", "external_id"),
    [
        ("https://boards.greenhouse.io/ottermere/jobs/1001", "greenhouse", "ottermere", "1001"),
        ("https://job-boards.greenhouse.io/ottermere/jobs/1001", "greenhouse", "ottermere", "1001"),
        ("https://boards.eu.greenhouse.io/ottermere/jobs/1001", "greenhouse", "ottermere", "1001"),
        (
            "https://job-boards.eu.greenhouse.io/ottermere/jobs/1001",
            "greenhouse",
            "ottermere",
            "1001",
        ),
        (f"https://jobs.lever.co/larkspur/{LEVER_ID}", "lever", "larkspur", LEVER_ID),
        (f"https://jobs.lever.co/larkspur/{LEVER_ID}/apply", "lever", "larkspur", LEVER_ID),
        (f"https://jobs.ashbyhq.com/quillon/{ASHBY_ID}", "ashby", "quillon", ASHBY_ID),
        (f"https://jobs.ashbyhq.com/quillon/{ASHBY_ID}/application", "ashby", "quillon", ASHBY_ID),
        # What people paste beside the address itself.
        (
            "  https://boards.greenhouse.io/otter-mere_2/jobs/1001/\n",
            "greenhouse",
            "otter-mere_2",
            "1001",
        ),
        ("HTTPS://Boards.Greenhouse.IO/ottermere/jobs/1001", "greenhouse", "ottermere", "1001"),
        (
            "https://boards.greenhouse.io/ottermere/jobs/1001?gh_jid=1001&t=é#app",
            "greenhouse",
            "ottermere",
            "1001",
        ),
        (
            f"https://jobs.lever.co/larkspur/{LEVER_ID}?lever-source=a/b",
            "lever",
            "larkspur",
            LEVER_ID,
        ),
        # A board's name may hold a dot after its first character.
        (
            "https://boards.greenhouse.io/ottermere.example/jobs/1001",
            "greenhouse",
            "ottermere.example",
            "1001",
        ),
        (
            f"https://jobs.lever.co/larkspur.example/{LEVER_ID}",
            "lever",
            "larkspur.example",
            LEVER_ID,
        ),
        (
            f"https://jobs.ashbyhq.com/quillon.example/{ASHBY_ID}",
            "ashby",
            "quillon.example",
            ASHBY_ID,
        ),
        # Lever answers a name in its own letter case alone.
        (
            f"https://jobs.lever.co/Larkspur.Example/{LEVER_ID}",
            "lever",
            "Larkspur.Example",
            LEVER_ID,
        ),
        # Greenhouse and Ashby answer one board under any letter case.
        ("https://boards.greenhouse.io/OtterMere/jobs/1001", "greenhouse", "ottermere", "1001"),
        (f"https://jobs.ashbyhq.com/Quillon/{ASHBY_ID.upper()}", "ashby", "quillon", ASHBY_ID),
    ],
)
def test_reads_the_source_board_and_posting_from_a_job_s_address(
    pasted: str, source: LinkSource, board: str, external_id: str
) -> None:
    assert read_address(pasted) == PostingAddress(source, board, external_id)


@pytest.mark.parametrize(
    "pasted",
    [
        "",
        "ottermere",
        "boards.greenhouse.io/ottermere/jobs/1001",
        "http://boards.greenhouse.io/ottermere/jobs/1001",
        "javascript://boards.greenhouse.io/ottermere/jobs/1001",
        # Another host, however it is dressed.
        "https://boards.greenhouse.io.example.com/ottermere/jobs/1001",
        "https://evilboards.greenhouse.io/ottermere/jobs/1001",
        "https://x.boards.greenhouse.io/ottermere/jobs/1001",
        "https://boards.greenhouse.io./ottermere/jobs/1001",
        "https://example.com/boards.greenhouse.io/ottermere/jobs/1001",
        "https://example.com?https://boards.greenhouse.io/ottermere/jobs/1001",
        "https://example.com\\@boards.greenhouse.io/ottermere/jobs/1001",
        "https://boards.greenhouse.io@example.com/ottermere/jobs/1001",
        f"https://{SIGNED_IN}boards.greenhouse.io/ottermere/jobs/1001",
        "https://@boards.greenhouse.io/ottermere/jobs/1001",
        "https://boards.greenhouse.io:443/ottermere/jobs/1001",
        "https://boards.greenhouse.io:/ottermere/jobs/1001",
        # A source the fetcher reads, but not board by board.
        "https://jobicy.com/jobs/1001-platform-engineer",
        # Letters beyond ASCII that fold or look like the right ones.
        "https://job-board\u017f.greenhouse.io/ottermere/jobs/1001",
        f"https://jobs.a\u0455hbyhq.com/quillon/{ASHBY_ID}",
        "https://boards.greenhouse\u3002io/ottermere/jobs/1001",
        "https://boards.greenhouse.io/ottermere/jobs/\u0661\u0660\u0660\u0661",
        # A path that is not one job's.
        "https://boards.greenhouse.io/ottermere",
        "https://boards.greenhouse.io/ottermere/jobs/",
        "https://boards.greenhouse.io/embed/job_app?for=ottermere&token=1001",
        "https://boards.greenhouse.io//ottermere/jobs/1001",
        "https://boards.greenhouse.io/ottermere/jobs/1001/../1002",
        "https://boards.greenhouse.io/../ottermere/jobs/1001",
        "https://boards.greenhouse.io/./jobs/1001",
        "https://boards.greenhouse.io/otter%2Fmere/jobs/1001",
        "https://boards.greenhouse.io/ottermere%2fjobs%2f1001",
        "https://boards.greenhouse.io/ottermere/jobs/10%3001",
        "https://boards.greenhouse.io/ottermere/jobs/1001;x=1",
        "https://boards.greenhouse.io/otter\tmere/jobs/1001",
        "https://boards.greenhouse.io/ottermere/jobs/1001\nhttps://example.com",
        "https://boards.greenhouse.io/ottermere/jobs/1001 and more",
        # A board's name or a posting's id its source would not write.
        f"https://boards.greenhouse.io/{'a' * 101}/jobs/1001",
        "https://boards.greenhouse.io/-ottermere/jobs/1001",
        "https://boards.greenhouse.io/.ottermere/jobs/1001",
        "https://boards.greenhouse.io/../jobs/1001",
        f"https://jobs.lever.co/../{LEVER_ID}",
        f"https://jobs.ashbyhq.com/./{ASHBY_ID}",
        "https://boards.greenhouse.io/ottermere/jobs/0",
        "https://boards.greenhouse.io/ottermere/jobs/-1",
        f"https://boards.greenhouse.io/ottermere/jobs/{'1' * 20}",
        f"https://boards.greenhouse.io/ottermere/jobs/{LEVER_ID}",
        "https://jobs.lever.co/larkspur/1001",
        f"https://jobs.lever.co/larkspur/{LEVER_ID}/thanks",
        # Lever answers no posting under an id in capitals.
        f"https://jobs.lever.co/larkspur/{LEVER_ID.upper()}",
    ],
)
def test_refuses_anything_that_is_not_one_job_s_address_on_a_board_it_reads(pasted: str) -> None:
    assert refusal(pasted) == "not-a-job-address"


def test_a_european_lever_address_is_refused_by_name_since_the_fetcher_never_asks_that_host() -> (
    None
):
    """The same name on Lever's main host can be another company's board."""
    assert refusal(f"https://jobs.eu.lever.co/larkspur/{LEVER_ID}") == "european-lever"
    assert refusal("https://jobs.eu.lever.co/") == "european-lever"
    assert refusal("https://jobs.eu.lever.co.example.com/larkspur") == "not-a-job-address"


def test_a_link_may_name_the_boards_that_the_fetcher_s_settings_may() -> None:
    settings = REPOSITORY / "fetcher" / "internal" / "settings" / "settings.go"
    [name] = re.findall(r"boardName += regexp\.MustCompile\(`\^(.+)\$`\)", settings.read_text())

    assert f"(?P<board>{name})" == BOARD


def test_says_why_an_employer_s_own_page_with_a_greenhouse_number_is_not_enough() -> None:
    assert refusal("https://jobs.example.com/openings/?gh_jid=1001") == "employer-page"
    assert refusal("https://example.com/careers#/job?x=1&gh_jid=1001") == "employer-page"
    # On Greenhouse's own host the number says nothing more than the path.
    assert refusal("https://boards.greenhouse.io/ottermere?gh_jid=1001") == "not-a-job-address"


def test_refuses_a_text_over_the_cap_before_reading_it() -> None:
    address = "https://boards.greenhouse.io/ottermere/jobs/1001?x="
    longest = address + "a" * (LONGEST_ADDRESS - len(address))

    assert read_address(longest).external_id == "1001"
    assert refusal(longest + "a") == "too-long"
    assert refusal(" " * LONGEST_ADDRESS + address) == "too-long"


def test_a_refusal_never_carries_what_was_pasted() -> None:
    with pytest.raises(AddressRefused) as refused:
        read_address(f"https://{SIGNED_IN}boards.greenhouse.io/ottermere/jobs/1001")

    assert "secret" not in repr(refused.value)
    assert refused.value.__cause__ is None
