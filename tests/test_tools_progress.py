from __future__ import annotations

import json
from collections.abc import Callable

import pytest
import respx
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.types import TextContent

from gachon_mcp import config
from gachon_mcp.auth import store
from gachon_mcp.errors import NotLoggedInError, ParseError
from gachon_mcp.tools import progress as progress_tools

Load = Callable[[str], str]

FAKE_PII = ("200000000", "hong gildong", "010-0000-0000", "02-000-0000", "192.0.2.1")


@pytest.fixture
def mcp(monkeypatch: pytest.MonkeyPatch) -> MCPServer:
    monkeypatch.setattr(config, "MIN_INTERVAL_S", 0)
    store.save_session("test-cookie")
    server = MCPServer("t")
    progress_tools.register(server)
    return server


def _text(result) -> str:
    return "".join(c.text for c in result.content if isinstance(c, TextContent))


async def test_tools_registered(mcp: MCPServer) -> None:
    names = {t.name for t in await mcp.list_tools()}
    assert {"get_progress", "get_grades"} <= names


async def test_get_progress(
    mcp: MCPServer, respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    route = respx_mock.get("/report/ubcompletion/progress.php", params={"id": "125773"}).respond(
        200, html=load_fixture("progress/progress_en.html")
    )
    async with Client(mcp) as c:
        result = await c.call_tool("get_progress", {"course_id": 125773})
    assert route.call_count == 1
    assert not result.is_error
    data = result.structured_content
    assert data is not None
    assert data["course_id"] == 125773
    assert len(data["rows"]) == 15
    first = data["rows"][0]
    assert first["required_seconds"] == 2088
    assert first["recognized_seconds"] == 2322
    assert first["satisfied"] is True
    assert first["views"] == 2
    assert data["unsatisfied_weeks"] == []

    # 직렬화한 결과 전체(구조화 출력과 텍스트 출력)에 개인정보가 없어야 한다.
    serialized = json.dumps(data, ensure_ascii=False) + _text(result)
    for value in FAKE_PII:
        assert value not in serialized


async def test_get_progress_redirects_to_variant(
    mcp: MCPServer, respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    # 일부 강좌는 progress.php가 303으로 user_progress_a.php로 가고 표 형식이 다르다.
    first = respx_mock.get("/report/ubcompletion/progress.php", params={"id": "122726"}).respond(
        303, headers={"Location": "/report/ubcompletion/user_progress_a.php?id=122726"}
    )
    variant = respx_mock.get(
        "/report/ubcompletion/user_progress_a.php", params={"id": "122726"}
    ).respond(200, html=load_fixture("progress/progress_a_ko.html"))
    async with Client(mcp) as c:
        result = await c.call_tool("get_progress", {"course_id": 122726})
    assert first.call_count == 1
    assert variant.call_count == 1
    assert not result.is_error
    data = result.structured_content
    assert data is not None
    assert data["course_id"] == 122726
    assert len(data["rows"]) == 15
    week2 = data["rows"][1]
    assert week2["recognized_seconds"] == 4910
    assert week2["views"] == 1
    assert week2["activity_done"] is True
    assert week2["attendance"] == "present"
    assert week2["satisfied"] is True
    assert data["unsatisfied_weeks"] == [3, 9, 10]
    assert data["late_weeks"] == [9]
    assert data["absent_weeks"] == [3, 10]

    serialized = json.dumps(data, ensure_ascii=False) + _text(result)
    for value in FAKE_PII:
        assert value not in serialized


async def test_get_grades(mcp: MCPServer, respx_mock: respx.MockRouter, load_fixture: Load) -> None:
    route = respx_mock.get("/grade/report/user/index.php", params={"id": "125773"}).respond(
        200, html=load_fixture("progress/grades_en.html")
    )
    async with Client(mcp) as c:
        result = await c.call_tool("get_grades", {"course_id": 125773})
    assert route.call_count == 1
    assert not result.is_error
    data = result.structured_content
    assert data is not None
    items = data["items"]
    assert len(items) == 5
    assert items[0]["is_category"] is True
    assert items[3]["grade"] == "70.00"
    assert items[1]["grade"] is None

    serialized = json.dumps(data, ensure_ascii=False) + _text(result)
    for value in FAKE_PII:
        assert value not in serialized


async def test_get_progress_parse_error(mcp: MCPServer, respx_mock: respx.MockRouter) -> None:
    respx_mock.get("/report/ubcompletion/progress.php").respond(
        200, html="<html><body><p>empty</p></body></html>"
    )
    async with Client(mcp) as c:
        result = await c.call_tool("get_progress", {"course_id": 1})
    assert result.is_error
    assert _text(result).endswith(ParseError().user_message)


async def test_not_logged_in() -> None:
    server = MCPServer("t")
    progress_tools.register(server)
    async with Client(server) as c:
        result = await c.call_tool("get_grades", {"course_id": 1})
    assert result.is_error
    assert _text(result).endswith(NotLoggedInError().user_message)
