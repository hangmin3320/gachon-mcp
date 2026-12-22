from __future__ import annotations

import json
from collections.abc import Callable
from datetime import datetime
from typing import Any

import httpx
import pytest
import respx
from mcp import Client
from mcp.types import TextContent

from gachon_mcp import config
from gachon_mcp.auth import store
from gachon_mcp.server import build_server
from gachon_mcp.tools import deadlines as tool_mod

Load = Callable[[str], str]
ICAL_URL = "https://cyber.gachon.ac.kr/calendar/export_execute.php?userid=1&authtoken=abc"
# iCal 전용 항목(산학멘토링 등)이 기간 안에 들도록 픽스처 캡처 하루 전으로 둔다.
NOW = datetime(2026, 12, 13, 12, 0, tzinfo=config.TZ)


@pytest.fixture(autouse=True)
def _fast_and_frozen(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MIN_INTERVAL_S", 0.0)
    monkeypatch.setattr(tool_mod, "_now", lambda: NOW)


def _text(result: Any) -> str:
    return "".join(c.text for c in result.content if isinstance(c, TextContent))


def _mock_upcoming(router: respx.MockRouter, load: Load) -> respx.Route:
    return router.get("/calendar/view.php", params={"view": "upcoming"}).mock(
        return_value=httpx.Response(200, text=load("deadlines/calendar_upcoming.html"))
    )


def _mock_ical(router: respx.MockRouter, load: Load) -> respx.Route:
    return router.get(ICAL_URL).mock(
        return_value=httpx.Response(200, text=load("deadlines/calendar_monthnow.ics"))
    )


def _mock_assign(router: respx.MockRouter, cmid: int, html: str) -> respx.Route:
    return router.get("/mod/assign/view.php", params={"id": str(cmid)}).mock(
        return_value=httpx.Response(200, text=html)
    )


async def _call(name: str, args: dict[str, Any]) -> Any:
    async with Client(build_server()) as c:
        return await c.call_tool(name, args)


async def test_list_deadlines_merges_ical_and_upcoming(
    respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    store.save_session("test-cookie")
    store.save_ical_url(ICAL_URL)
    ical = _mock_ical(respx_mock, load_fixture)
    upcoming = _mock_upcoming(respx_mock, load_fixture)

    result = await _call("list_deadlines", {"days": 14})
    assert not result.is_error, _text(result)
    assert ical.called and upcoming.called
    data = result.structured_content
    assert data is not None
    titles = [d["title"] for d in data["deadlines"]]
    # 이미 지난 항목(12-04, 12-08)과 14일 밖의 VOD(12-31)는 빠진다.
    assert titles == [
        "산학멘토링 증빙 제출",
        "최종발표 과제 제출",
        "[제출함] 최종 레포트",
        "기말 고사 점수 개별 공지",
    ]
    report = data["deadlines"][2]
    assert report["source"] == "ical+upcoming"
    assert report["cmid"] == 1214631 and report["kind"] == "assign"
    assert any("date_only" in n for n in data["notes"])
    assert "authtoken" not in _text(result)


async def test_list_deadlines_without_ical_uses_upcoming_only(
    respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    store.save_session("test-cookie")
    _mock_upcoming(respx_mock, load_fixture)

    result = await _call("list_deadlines", {"days": 30})
    assert not result.is_error, _text(result)
    data = result.structured_content
    assert data is not None
    assert all(d["source"] == "upcoming" for d in data["deadlines"])
    assert [d["kind"] for d in data["deadlines"]] == ["assign", "assign", "vod", "vod", "vod"]
    assert any("iCal URL이 없어" in n for n in data["notes"])


async def test_list_deadlines_ical_only_when_not_logged_in(
    respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    store.save_ical_url(ICAL_URL)
    _mock_ical(respx_mock, load_fixture)

    result = await _call("list_deadlines", {})
    assert not result.is_error, _text(result)
    data = result.structured_content
    assert data is not None
    assert {d["source"] for d in data["deadlines"]} == {"ical"}
    assert any("일정 페이지를 읽지 못해" in n for n in data["notes"])


async def test_list_deadlines_requires_login_without_ical() -> None:
    result = await _call("list_deadlines", {})
    assert result.is_error
    assert "로그인이 필요합니다" in _text(result)


async def test_list_todo_keeps_only_unsubmitted(
    respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    store.save_session("test-cookie")
    store.save_ical_url(ICAL_URL)
    _mock_ical(respx_mock, load_fixture)
    _mock_upcoming(respx_mock, load_fixture)
    # 1214631은 미제출 화면, 1270383은 채점자 화면으로 응답한다.
    unsubmitted = _mock_assign(
        respx_mock, 1214631, load_fixture("deadlines/assign_en_noattempt_overdue.html")
    )
    grader = _mock_assign(
        respx_mock, 1270383, load_fixture("deadlines/assign_ko_grader_summary.html")
    )

    result = await _call("list_todo", {"days": 14})
    assert not result.is_error, _text(result)
    assert unsubmitted.called and grader.called
    data = result.structured_content
    assert data is not None
    assert data["checked"] == 2
    assert data["skipped_grader"] == 1
    by_status: dict[str, list[str]] = {}
    for item in data["items"]:
        by_status.setdefault(item["status"], []).append(item["title"])
    assert by_status["not_submitted"] == ["[제출함] 최종 레포트"]
    # iCal에만 있는 항목은 종류를 몰라 확인하지 못한 것으로 표시한다.
    assert by_status["unchecked_kind"] == ["산학멘토링 증빙 제출", "최종발표 과제 제출"]
    assert "기말 고사 점수 개별 공지" not in _text(result)


async def test_list_todo_drops_submitted_and_marks_vod(
    respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    store.save_session("test-cookie")
    _mock_upcoming(respx_mock, load_fixture)
    _mock_assign(respx_mock, 1214631, load_fixture("deadlines/assign_ko_submitted.html"))
    _mock_assign(respx_mock, 1270383, load_fixture("deadlines/assign_en_noattempt_overdue.html"))

    result = await _call("list_todo", {"days": 30})
    assert not result.is_error, _text(result)
    data = result.structured_content
    assert data is not None
    assert data["skipped_submitted"] == 1
    statuses = [(i["kind"], i["status"]) for i in data["items"]]
    assert statuses == [
        ("assign", "not_submitted"),
        ("vod", "unchecked_kind"),
        ("vod", "unchecked_kind"),
        ("vod", "unchecked_kind"),
    ]
    assert data["items"][0]["cmid"] == 1270383


async def test_list_todo_respects_max_checks(
    respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    store.save_session("test-cookie")
    _mock_upcoming(respx_mock, load_fixture)
    first = _mock_assign(
        respx_mock, 1214631, load_fixture("deadlines/assign_en_noattempt_overdue.html")
    )
    second = _mock_assign(
        respx_mock, 1270383, load_fixture("deadlines/assign_en_noattempt_overdue.html")
    )

    result = await _call("list_todo", {"days": 14, "max_checks": 1})
    assert not result.is_error, _text(result)
    assert first.call_count == 1
    assert not second.called
    data = result.structured_content
    assert data is not None
    assert data["checked"] == 1
    assert [(i["cmid"], i["status"]) for i in data["items"]] == [
        (1214631, "not_submitted"),
        (1270383, "unchecked_limit"),
    ]


async def test_list_todo_reports_fetch_error(
    respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    store.save_session("test-cookie")
    _mock_upcoming(respx_mock, load_fixture)
    _mock_assign(respx_mock, 1214631, load_fixture("deadlines/assign_en_noattempt_overdue.html"))
    respx_mock.get("/mod/assign/view.php", params={"id": "1270383"}).mock(
        return_value=httpx.Response(404)
    )

    result = await _call("list_todo", {"days": 14})
    assert not result.is_error, _text(result)
    data = result.structured_content
    assert data is not None
    assert [i["status"] for i in data["items"]] == ["not_submitted", "unchecked_error"]


async def test_get_assignment(respx_mock: respx.MockRouter, load_fixture: Load) -> None:
    store.save_session("test-cookie")
    route = _mock_assign(respx_mock, 1219187, load_fixture("deadlines/assign_en_graded_early.html"))
    result = await _call("get_assignment", {"cmid": 1219187})
    assert not result.is_error, _text(result)
    assert route.called
    data = result.structured_content
    assert data is not None
    assert data["submitted"] is True and data["graded"] is True
    assert data["timing"] == "early"
    assert "files" not in data
    assert (data["file_count"], data["file_types"]) == (2, ["docx", "py"])
    assert data["intro_files"]  # 교수가 올린 안내 파일 이름은 그대로 둔다
    serialized = json.dumps(data, ensure_ascii=False) + _text(result)
    assert "PHW1_Report.docx" not in serialized and "phw1.py" not in serialized


async def test_get_assignment_grader_has_no_student_info(
    respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    store.save_session("test-cookie")
    _mock_assign(respx_mock, 1270383, load_fixture("deadlines/assign_ko_grader_summary.html"))
    result = await _call("get_assignment", {"cmid": 1270383})
    data = result.structured_content
    assert data is not None
    assert data["role"] == "grader"
    assert data["submitted"] is None and data["file_count"] == 0 and data["file_types"] == []
    assert data["grader_summary"] == {"participants": 79, "submitted": 0, "needs_grading": 0}


async def test_list_quizzes(respx_mock: respx.MockRouter, load_fixture: Load) -> None:
    store.save_session("test-cookie")
    route = respx_mock.get("/mod/quiz/index.php", params={"id": "125773"}).mock(
        return_value=httpx.Response(200, text=load_fixture("deadlines/quiz_index_en.html"))
    )
    result = await _call("list_quizzes", {"course_id": 125773})
    assert not result.is_error, _text(result)
    assert route.called
    data = result.structured_content
    assert data is not None
    (quiz,) = data["result"]
    assert quiz["cmid"] == 1219659 and quiz["name"] == "Open-Book Quiz"
