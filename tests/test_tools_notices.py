from __future__ import annotations

from collections.abc import Callable
from urllib.parse import parse_qs, urlsplit

import pytest
import respx
from mcp import Client
from mcp.server.mcpserver import MCPServer

from gachon_mcp import config
from gachon_mcp.auth import store
from gachon_mcp.tools import notices

Load = Callable[[str], str]


@pytest.fixture(autouse=True)
def _fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(config, "MIN_INTERVAL_S", 0)
    store.save_session("test-cookie")


def _server() -> MCPServer:
    mcp = MCPServer("t")
    notices.register(mcp)
    return mcp


def _query(route: respx.Route) -> dict[str, list[str]]:
    return parse_qs(urlsplit(str(route.calls.last.request.url)).query)


async def test_tools_registered() -> None:
    names = {t.name for t in await _server().list_tools()}
    assert {"list_notices", "get_notice"} <= names


async def test_list_notices_default_query(respx_mock: respx.MockRouter, load_fixture: Load) -> None:
    route = respx_mock.get("/mod/ubboard/my.php").respond(200, html=load_fixture("notices/my.html"))
    async with Client(_server()) as c:
        result = await c.call_tool("list_notices", {})
    assert not result.is_error
    assert _query(route) == {}
    data = result.structured_content
    assert data is not None
    assert len(data["items"]) == 15
    assert data["last_page"] == 5
    assert data["items"][0]["article_id"] == 1181706


async def test_list_notices_search_query(respx_mock: respx.MockRouter, load_fixture: Load) -> None:
    route = respx_mock.get("/mod/ubboard/my.php").respond(200, html=load_fixture("notices/my.html"))
    async with Client(_server()) as c:
        result = await c.call_tool(
            "list_notices", {"keyword": "기말", "search_in": "content", "page": 2}
        )
    assert not result.is_error
    assert _query(route) == {"keyfield": ["content"], "keyword": ["기말"], "page": ["2"]}


async def test_list_notices_course_filter(respx_mock: respx.MockRouter, load_fixture: Load) -> None:
    # 사이트가 mc를 무시하고 전체 목록을 돌려준 경우에도 해당 강좌만 남긴다.
    route = respx_mock.get("/mod/ubboard/my.php").respond(200, html=load_fixture("notices/my.html"))
    async with Client(_server()) as c:
        result = await c.call_tool("list_notices", {"course_id": 125658})
    assert not result.is_error
    assert _query(route) == {"mc": ["125658"]}
    data = result.structured_content
    assert data is not None
    assert len(data["items"]) == 3
    assert {i["course_code"] for i in data["items"]} == {"90005_001"}


async def test_list_notices_rejects_bad_page(respx_mock: respx.MockRouter) -> None:
    async with Client(_server()) as c:
        result = await c.call_tool("list_notices", {"page": 0})
    assert result.is_error


async def test_get_notice_query(respx_mock: respx.MockRouter, load_fixture: Load) -> None:
    route = respx_mock.get("/mod/ubboard/article.php").respond(
        200, html=load_fixture("notices/article_attachment.html")
    )
    async with Client(_server()) as c:
        result = await c.call_tool("get_notice", {"board_cmid": 1199510, "article_id": 1177733})
    assert not result.is_error
    assert _query(route) == {"id": ["1199510"], "bwid": ["1177733"]}
    data = result.structured_content
    assert data is not None
    assert data["author"] == "인물F"
    assert len(data["attachments"]) == 1


async def test_list_notices_not_logged_in() -> None:
    store.clear()
    async with Client(_server()) as c:
        result = await c.call_tool("list_notices", {})
    assert result.is_error
