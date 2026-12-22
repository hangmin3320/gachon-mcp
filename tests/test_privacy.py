from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Any

import pytest
from pydantic import BaseModel, TypeAdapter

from gachon_mcp.config import TZ
from gachon_mcp.parsers.courses import parse_course_outline, parse_courses
from gachon_mcp.parsers.deadlines import (
    parse_assignment,
    parse_ical,
    parse_quiz_index,
    parse_upcoming,
    parse_vod_index,
)
from gachon_mcp.parsers.materials import parse_folder, parse_ubfile_view
from gachon_mcp.parsers.notices import parse_notice, parse_notice_list
from gachon_mcp.parsers.progress import parse_grades, parse_progress
from gachon_mcp.privacy import KEEP_IDS_ENV, scrub, scrub_obj

Load = Callable[[str], str]


@pytest.fixture(autouse=True)
def _ids_on(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(KEEP_IDS_ENV, raising=False)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("연락처 010-1234-5678", "연락처 [전화번호]"),
        ("01012345678", "[전화번호]"),
        ("011 123 4567", "[전화번호]"),
        ("접속 IP 192.168.0.12 에서", "접속 IP [IP] 에서"),
        ("10.0.0.1,172.16.1.1", "[IP],[IP]"),
        ("마감 2026-12-08 22:00", "마감 2026-12-08 22:00"),
        ("버전 1.2.3", "버전 1.2.3"),
        ("999.1.1.1", "999.1.1.1"),
        ("학수번호 12345_01", "학수번호 12345_01"),
        # L6: 점 구분, 국가번호
        ("010.1234.5678", "[전화번호]"),
        ("+82 10-1234-5678", "[전화번호]"),
        ("+82-10-1234-5678", "[전화번호]"),
        ("+821012345678", "[전화번호]"),
        ("문의 someone@example.com 로", "문의 [이메일] 로"),
        ("a.b+c@mail.example.co.kr", "[이메일]"),
    ],
)
def test_scrub(raw: str, expected: str) -> None:
    assert scrub(raw) == expected


class Item(BaseModel):
    title: str
    note: str | None = None
    count: int = 0


def test_scrub_obj_recursive() -> None:
    data = {
        "a": ["010-1111-2222", ("1.2.3.4", 5)],
        "b": Item(title="ip 8.8.8.8", note="010 1111 2222", count=3),
        "c": None,
        "d": 1.5,
    }
    assert scrub_obj(data) == {
        "a": ["[전화번호]", ("[IP]", 5)],
        "b": {"title": "ip [IP]", "note": "[전화번호]", "count": 3},
        "c": None,
        "d": 1.5,
    }


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("202012345", "[학번]"),
        ("2019123456", "[학번]"),
        ("학번 20261234", "학번 [학번]"),  # 34일은 날짜가 아니다
        ("학번20261234", "학번[학번]"),
        ("1999123456 홍", "[학번] 홍"),
        ("2020123456_과제1.pdf", "[학번]_과제1.pdf"),
        ("과제1_2020123456.pdf", "과제1_[학번].pdf"),
        ("(2020123456)", "([학번])"),
        ("20201234, 20211234", "[학번], [학번]"),
    ],
)
def test_scrub_masks_student_ids(raw: str, expected: str) -> None:
    assert scrub(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "20261222",  # 유효한 YYYYMMDD 날짜
        "마감 20260131까지",
        "2026-12-22",
        "2026.12.22",
        "2026/12/22 23:59",
        "12:2026123456",
        "010-1234-5678은 [전화번호]",  # 전화번호는 따로 가린다
        "1234567890",  # 19·20으로 시작하지 않는다
        "2020123",  # 7자리
        "20201234567",  # 11자리
        "2020123456.5",  # 소수
        "v2020123456-1",
        "https://cyber.gachon.ac.kr/mod/ubboard/article.php?id=2020123456&bwid=2019123456",
        "링크 https://cyber.gachon.ac.kr/pluginfile.php/2020123456/x/2019123456_a.pdf 참고",
        "www.example.com/2020123456",
        "/mod/assign/view.php?id=2020123456",
    ],
)
def test_scrub_keeps_non_ids(raw: str) -> None:
    expected = raw.replace("010-1234-5678", "[전화번호]")
    assert scrub(raw) == expected


def test_scrub_keep_ids_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(KEEP_IDS_ENV, "1")
    assert scrub("학번 2020123456, 010-1234-5678") == "학번 2020123456, [전화번호]"
    monkeypatch.setenv(KEEP_IDS_ENV, "0")
    assert scrub("학번 2020123456") == "학번 [학번]"


def _strings(obj: Any, key: str = "") -> Iterator[tuple[str, str]]:
    if isinstance(obj, str):
        yield key, obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from _strings(v, str(k))
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v, key)


def _tool_outputs(load: Load) -> list[Any]:
    now = datetime(2026, 12, 14, 12, 0, tzinfo=TZ)
    outputs: list[Any] = [
        parse_courses(load("dashboard/home.html")),
        parse_notice_list(load("notices/my.html")),
        parse_notice(load("notices/article_attachment.html")),
        parse_ical(load("deadlines/calendar_monthnow.ics")),
        parse_upcoming(load("deadlines/calendar_upcoming.html")),
        parse_quiz_index(load("deadlines/quiz_index_en.html")),
        parse_vod_index(load("deadlines/vod_index_en.html")),
        parse_folder(load("materials/folder.html")),
        parse_ubfile_view(load("materials/ubfile_view.html")),
        parse_grades(load("progress/grades_en.html")),
        parse_progress(load("progress/progress_a_ko.html")),
        parse_progress(load("progress/progress_en.html")),
    ]
    for name in ("en_weeks_folder", "ko_labels", "ko_mixed", "ko_weeks"):
        outputs.append(parse_course_outline(load(f"course/{name}.html"), year=2026))
    for name in (
        "assign_en_graded_early",
        "assign_en_group",
        "assign_en_noattempt_overdue",
        "assign_ko_grader_summary",
        "assign_ko_onlinetext_graded",
        "assign_ko_submitted",
    ):
        outputs.append(parse_assignment(load(f"deadlines/{name}.html"), now=now))
    # gachon_tool이 scrub_obj에 넘기는 것과 같은 JSON 형태로 바꾼다.
    return [json.loads(json.dumps(TypeAdapter(Any).dump_python(o, mode="json"))) for o in outputs]


def test_scrub_keeps_urls_in_all_tool_outputs(load_fixture: Load) -> None:
    urls = 0
    for raw in _tool_outputs(load_fixture):
        for key, value in _strings(raw):
            if key in ("url", "href") or value.startswith(("http://", "https://")):
                urls += 1
                assert scrub(value) == value, (key, value)
                # 학번 모양 숫자가 쿼리에 들어가도 URL은 그대로다.
                probe = value + ("&" if "?" in value else "?") + "itemid=2020123456"
                assert scrub(probe) == probe
    assert urls > 50
