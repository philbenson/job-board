"""Which threads read the HTML of a posting, once for each time that it was read."""

import threading

import pytest

from job_board.postings.visible_text import shown_words


def readings(monkeypatch: pytest.MonkeyPatch) -> list[threading.Thread]:
    threads: list[threading.Thread] = []

    def read(html: str) -> str:
        threads.append(threading.current_thread())
        return shown_words(html)

    monkeypatch.setattr("job_board.postings.posting_text.shown_words", read)
    return threads
