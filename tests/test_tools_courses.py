from __future__ import annotations

from collections.abc import Callable

import pytest
import respx
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.types import TextContent

from gachon_mcp import config
from gachon_mcp.auth import store
from gachon_mcp.errors import NotLoggedInError
from gachon_mcp.tools import courses as courses_tools

Load = Callable[[str], str]


@pytest.fixture
def mcp(monkeypatch: pytest.MonkeyPatch) -> MCPServer:
    monkeypatch.setattr(config, "MIN_INTERVAL_S", 0)
    store.save_session("test-cookie")
    server = MCPServer("t")
    courses_tools.register(server)
    return server


def _text(result) -> str:
    return "".join(c.text for c in result.content if isinstance(c, TextContent))


async def test_tools_registered(mcp: MCPServer) -> None:
    names = {t.name for t in await mcp.list_tools()}
    assert {"list_courses", "get_course_outline"} <= names


async def test_list_courses(
    mcp: MCPServer, respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    route = respx_mock.get("/").respond(200, html=load_fixture("dashboard/home.html"))
    async with Client(mcp) as c:
        result = await c.call_tool("list_courses", {})
        assert not result.is_error
        assert result.structured_content is not None
        courses = result.structured_content["result"]
        assert len(courses) == 10

        result = await c.call_tool("list_courses", {"include_non_curricular": False})
        assert result.structured_content is not None
        curricular = result.structured_content["result"]
        assert len(curricular) == 8
        assert all(course["category"] == "교과 과정" for course in curricular)
    assert route.call_count == 2


async def test_get_course_outline_week(
    mcp: MCPServer, respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    route = respx_mock.get("/course/view.php", params={"id": "124870"}).respond(
        200, html=load_fixture("course/ko_weeks.html")
    )
    async with Client(mcp) as c:
        result = await c.call_tool("get_course_outline", {"course_id": 124870})
        assert not result.is_error
        assert result.structured_content is not None
        assert len(result.structured_content["sections"]) == 16

        result = await c.call_tool("get_course_outline", {"course_id": 124870, "week": 15})
        assert result.structured_content is not None
        sections = result.structured_content["sections"]
        assert [s["number"] for s in sections] == [15]
        assert sections[0]["is_current"] is True
        assert sections[0]["notice_text"] == "수업시간에 기말고사"
    assert route.call_count == 2


async def test_get_course_outline_missing_week(
    mcp: MCPServer, respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    respx_mock.get("/course/view.php").respond(200, html=load_fixture("course/ko_weeks.html"))
    async with Client(mcp) as c:
        result = await c.call_tool("get_course_outline", {"course_id": 124870, "week": 40})
        assert result.is_error
        assert _text(result).endswith("이 강좌에는 40주차가 없습니다.")


async def test_get_course_outline_truncates_long_text(
    mcp: MCPServer, respx_mock: respx.MockRouter
) -> None:
    long_text = "가" * 3000
    html = (
        '<html><body class="format-ubsweeks course-9"><div id="region-main"><ul>'
        '<li id="section-1" class="section main"><h3 class="sectionname">1주차</h3>'
        '<div class="content"><div class="summary"></div><ul class="section">'
        '<li class="activity label modtype_label" id="module-11"><div class="activityinstance">'
        f'<div class="contentwithoutlink"><p>{long_text}</p></div></div></li>'
        '<li class="activity ubfile modtype_ubfile" id="module-12"><div class="activityinstance">'
        '<a href="/mod/ubfile/view.php?id=12"><span class="instancename">자료</span></a></div>'
        '<div class="contentafterlink"><p>짧은 설명</p></div></li>'
        "</ul></div></li></ul></div></body></html>"
    )
    respx_mock.get("/course/view.php").respond(200, html=html)
    async with Client(mcp) as c:
        result = await c.call_tool("get_course_outline", {"course_id": 9})
        assert result.structured_content is not None
        label, ubfile = result.structured_content["sections"][0]["activities"]
        assert label["truncated"] is True
        assert len(label["text"]) == courses_tools.TEXT_LIMIT + 1
        assert ubfile["truncated"] is False
        assert ubfile["description"] == "짧은 설명"


async def test_not_logged_in() -> None:
    server = MCPServer("t")
    courses_tools.register(server)
    async with Client(server) as c:
        result = await c.call_tool("list_courses", {})
        assert result.is_error
        assert _text(result).endswith(NotLoggedInError().user_message)
