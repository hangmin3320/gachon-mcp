from __future__ import annotations

from datetime import datetime

import pytest

from gachon_mcp.config import TZ
from gachon_mcp.parsers._base import abs_url, match_label, parse, parse_dt, query_int, text


def test_text_normalizes_whitespace() -> None:
    tree = parse("<div id='x'>  가나\n\t <b>다라</b>  </div>")
    assert text(tree.css_first("#x")) == "가나 다라"
    assert text(tree.css_first("#missing")) == ""
    assert text(None) == ""


@pytest.mark.parametrize(
    ("s", "expected"),
    [
        ("2026-12-08 22:00", datetime(2026, 12, 8, 22, 0, tzinfo=TZ)),
        ("2026-12-08 22:00:30", datetime(2026, 12, 8, 22, 0, 30, tzinfo=TZ)),
        ("  2026-12-08   22:00 ", datetime(2026, 12, 8, 22, 0, tzinfo=TZ)),
        ("내일", None),
        ("", None),
    ],
)
def test_parse_dt(s: str, expected: datetime | None) -> None:
    result = parse_dt(s)
    assert result == expected
    if result is not None:
        assert result.tzinfo is TZ


def test_query_int() -> None:
    url = "https://cyber.gachon.ac.kr/mod/ubboard/article.php?id=12&bwid=345"
    assert query_int(url, "id") == 12
    assert query_int(url, "bwid") == 345
    assert query_int(url, "page") is None
    assert query_int("/x.php?id=abc", "id") is None


def test_match_label() -> None:
    table = {"due": ["마감 일시", "Due date"], "status": ["제출 여부", "Submission status"]}
    assert match_label("마감일시", table) == "due"
    assert match_label("  due   DATE ", table) == "due"
    assert match_label("Submission status", table) == "status"
    assert match_label("기타", table) is None


def test_abs_url() -> None:
    assert abs_url("/course/view.php?id=1") == "https://cyber.gachon.ac.kr/course/view.php?id=1"
    assert abs_url("view.php?id=1") == "https://cyber.gachon.ac.kr/view.php?id=1"
    assert abs_url("https://cyber.gachon.ac.kr/a") == "https://cyber.gachon.ac.kr/a"
