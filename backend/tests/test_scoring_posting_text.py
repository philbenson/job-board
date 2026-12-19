from job_board.scoring.posting_text import (
    MAX_DESCRIPTION_CHARACTERS,
    MAX_FIELD_CHARACTERS,
    MAX_POSTING_TEXT_CHARACTERS,
    plain_text,
    posting_text,
)

MEGABYTE = 1024 * 1024


def test_drops_the_tags_and_keeps_the_words_apart_across_blocks() -> None:
    html = (
        "<h2>About</h2><p>We build <strong>boards</strong>.</p><ul><li>Python</li><li>Go</li></ul>"
    )
    assert plain_text(html) == "About We build boards. Python Go"


def test_decodes_entities() -> None:
    assert plain_text("<p>Salt &amp; pepper &lt;3 caf&eacute; &#8212; &#x41;</p>") == (
        "Salt & pepper <3 café — A"
    )


def test_drops_scripts_and_styles_with_their_contents() -> None:
    html = (
        "<style>p { color: red }</style><p>Kept</p>"
        "<script>alert('dropped')</script><SCRIPT type='x'>also dropped</SCRIPT> and this"
    )
    assert plain_text(html) == "Kept and this"


def test_collapses_whitespace() -> None:
    assert plain_text("  one\n\n\ttwo  <br>  three&nbsp; four ") == "one two three four"


def test_keeps_the_start_and_the_end_of_a_description_that_is_too_long() -> None:
    start, middle, end = "s" * 4500, "m" * 4000, "e" * 1500
    text = plain_text(f"<p>{start}{middle}{end}</p>")
    assert text == f"{start} [part of the description is left out here] {end}"
    assert len(text) == MAX_DESCRIPTION_CHARACTERS


def test_keeps_a_description_of_the_longest_length_whole() -> None:
    longest = "d" * MAX_DESCRIPTION_CHARACTERS
    assert plain_text(longest) == longest
    assert "left out here" in plain_text(longest + "d")


def test_reads_the_pay_and_the_office_days_in_the_last_paragraph_of_a_long_posting() -> None:
    closing = "The base pay range is $150,000 to $180,000 a year. Three days a week in the office."
    html = "<p>We make maps for ferries.</p>" * 240 + f"<p>{closing}</p>"
    text = posting_text(
        title="Engineer", company="Example Co", location="Fairview", content_html=html
    )
    assert text.endswith(closing)
    assert "Description: We make maps for ferries. We make" in text


def test_gives_the_title_company_location_and_description() -> None:
    text = posting_text(
        title="Staff Engineer",
        company="Example Co",
        location="Remote",
        content_html="<p>Build things.</p>",
    )
    assert text == (
        "Title: Staff Engineer\nCompany: Example Co\nLocation: Remote\nDescription: Build things."
    )


def test_says_what_the_source_left_out() -> None:
    text = posting_text(title="Engineer", company=" ", location=None, content_html=None)
    assert text == (
        "Title: Engineer\nCompany: not given\nLocation: not given\nDescription: not given"
    )


def test_says_when_the_company_is_only_the_name_of_its_board() -> None:
    text = posting_text(
        title="Engineer",
        company="ottermere-analytics",
        company_is_the_board=True,
        location="Lisbon",
        content_html="<p>Build things.</p>",
    )
    assert text == (
        "Title: Engineer\nCompany: ottermere-analytics (the name of its job board)\n"
        "Location: Lisbon\nDescription: Build things."
    )


def test_gives_the_workplace_and_the_pay_when_the_source_does() -> None:
    text = posting_text(
        title="Engineer",
        company="Example Co",
        location="Lisbon",
        workplace="hybrid",
        pay_summary="EUR 62000\n to 74500 per year",
        content_html="<p>Build things.</p>",
    )
    assert text == (
        "Title: Engineer\nCompany: Example Co\nLocation: Lisbon\nWorkplace: hybrid\n"
        "Pay: EUR 62000 to 74500 per year\nDescription: Build things."
    )


def test_gives_the_sources_level_tag_as_a_hint_that_may_be_wrong() -> None:
    text = posting_text(
        title="Engineer",
        company="Example Co",
        location="Lisbon",
        source_level="Senior,\n Director",
        content_html="<p>Build things.</p>",
    )
    assert text == (
        "Title: Engineer\nCompany: Example Co\nLocation: Lisbon\n"
        "Level (the source's own tag, which may be wrong): Senior, Director\n"
        "Description: Build things."
    )


def test_keeps_words_apart_where_a_block_or_a_break_opens() -> None:
    assert plain_text("one<br>two<br/>three<div>four</div>five") == "one two three four five"


def test_cuts_every_field_so_the_whole_text_has_a_bound() -> None:
    text = posting_text(
        title="t" * MEGABYTE,
        company="c" * MEGABYTE,
        company_is_the_board=True,
        location="l" * MEGABYTE,
        workplace="w" * MEGABYTE,
        pay_summary="p" * MEGABYTE,
        source_level="s" * MEGABYTE,
        content_html="<p>" + "d" * MEGABYTE + "</p>",
    )
    assert len(text) == MAX_POSTING_TEXT_CHARACTERS
    title, company, location, workplace, pay, level, _ = text.split("\n")
    assert title == "Title: " + "t" * MAX_FIELD_CHARACTERS
    assert company == ("Company: " + "c" * MAX_FIELD_CHARACTERS + " (the name of its job board)")
    assert location == "Location: " + "l" * MAX_FIELD_CHARACTERS
    assert workplace == "Workplace: " + "w" * MAX_FIELD_CHARACTERS
    assert pay == "Pay: " + "p" * MAX_FIELD_CHARACTERS
    assert level.endswith("wrong): " + "s" * MAX_FIELD_CHARACTERS)


def test_bounds_the_text_of_a_megabyte_title_alone() -> None:
    text = posting_text(title="t" * MEGABYTE, company=" ", location=None, content_html=None)
    assert len(text) < MAX_POSTING_TEXT_CHARACTERS
