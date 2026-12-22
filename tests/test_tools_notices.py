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
    monkeypatch.setattr(notices, "_board_kinds", {})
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


# 게시글 픽스처는 강좌 124870(ko_weeks)의 과목공지 게시판(1199510) 글이다.
ARTICLE_COURSE = 124870
NOTICE_BOARD = 1199510
REFUSED = "공지 게시판의 글만 열 수 있습니다."


def _article(load_fixture: Load, *, course_id: int | None, cmid: int | None) -> str:
    html = load_fixture("notices/article_attachment.html")
    html = html.replace(f"course-{ARTICLE_COURSE} ", f"course-{course_id} " if course_id else "")
    return html.replace(f"cmid-{NOTICE_BOARD} ", f"cmid-{cmid} " if cmid else "")


def _assert_refused(result: object, load_fixture: Load) -> None:
    text = str(result)
    assert getattr(result, "is_error", False)
    assert REFUSED in text
    assert getattr(result, "structured_content", None) is None
    # 거부한 출력에는 게시글 제목·본문·첨부 이름이 없다.
    for leaked in ("부정행위 방지", "본문 예시 텍스트", "유의사항.pdf", "인물F"):
        assert leaked not in text


async def test_get_notice_query(respx_mock: respx.MockRouter, load_fixture: Load) -> None:
    route = respx_mock.get("/mod/ubboard/article.php").respond(
        200, html=load_fixture("notices/article_attachment.html")
    )
    outline = respx_mock.get("/course/view.php").respond(
        200, html=load_fixture("course/ko_weeks.html")
    )
    async with Client(_server()) as c:
        result = await c.call_tool("get_notice", {"board_cmid": 1199510, "article_id": 1177733})
        assert not result.is_error
        assert _query(route) == {"id": ["1199510"], "bwid": ["1177733"]}
        assert _query(outline) == {"id": [str(ARTICLE_COURSE)]}
        data = result.structured_content
        assert data is not None
        assert data["author"] == "인물F"
        assert len(data["attachments"]) == 1

        # 같은 프로세스에서는 게시판 종류를 기억해 목차를 다시 받지 않는다.
        again = await c.call_tool("get_notice", {"board_cmid": 1199510, "article_id": 1177733})
    assert not again.is_error
    assert outline.call_count == 1
    assert route.call_count == 2


@pytest.mark.parametrize(
    ("fixture", "course_id", "board_cmid"),
    [
        ("ko_weeks", ARTICLE_COURSE, 1199511),  # 질의응답
        ("ko_labels", 124239, 1200378),  # 일반 게시판(mod_icon/ubboard)
        ("ko_labels", 124239, 1214630),  # 일반 게시판(테마 기본 아이콘)
        ("ko_weeks", ARTICLE_COURSE, 999999),  # 목차에 없는 게시판
    ],
)
async def test_get_notice_refuses_non_notice_boards(
    respx_mock: respx.MockRouter,
    load_fixture: Load,
    fixture: str,
    course_id: int,
    board_cmid: int,
) -> None:
    respx_mock.get("/mod/ubboard/article.php").respond(
        200, html=_article(load_fixture, course_id=course_id, cmid=board_cmid)
    )
    respx_mock.get("/course/view.php").respond(200, html=load_fixture(f"course/{fixture}.html"))
    async with Client(_server()) as c:
        result = await c.call_tool("get_notice", {"board_cmid": board_cmid, "article_id": 1})
    _assert_refused(result, load_fixture)


async def test_get_notice_refuses_without_course_id(
    respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    respx_mock.get("/mod/ubboard/article.php").respond(
        200, html=_article(load_fixture, course_id=None, cmid=None)
    )
    outline = respx_mock.get("/course/view.php").respond(
        200, html=load_fixture("course/ko_weeks.html")
    )
    async with Client(_server()) as c:
        result = await c.call_tool("get_notice", {"board_cmid": NOTICE_BOARD, "article_id": 1})
    _assert_refused(result, load_fixture)
    assert not outline.called


async def test_get_notice_refuses_cmid_mismatch(
    respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    # 게시글 페이지가 다른 게시판(질의응답)의 글이면 요청한 board_cmid가 공지여도 거부한다.
    respx_mock.get("/mod/ubboard/article.php").respond(
        200, html=_article(load_fixture, course_id=ARTICLE_COURSE, cmid=1199511)
    )
    respx_mock.get("/course/view.php").respond(200, html=load_fixture("course/ko_weeks.html"))
    async with Client(_server()) as c:
        result = await c.call_tool("get_notice", {"board_cmid": NOTICE_BOARD, "article_id": 1})
    _assert_refused(result, load_fixture)


async def test_get_notice_refuses_when_outline_fails(
    respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    respx_mock.get("/mod/ubboard/article.php").respond(
        200, html=load_fixture("notices/article_attachment.html")
    )
    respx_mock.get("/course/view.php").respond(200, html="<html><body></body></html>")
    async with Client(_server()) as c:
        result = await c.call_tool("get_notice", {"board_cmid": NOTICE_BOARD, "article_id": 1})
    _assert_refused(result, load_fixture)


async def test_get_notice_cached_non_notice_skips_article(
    respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    article = respx_mock.get("/mod/ubboard/article.php").respond(
        200, html=_article(load_fixture, course_id=ARTICLE_COURSE, cmid=1199511)
    )
    respx_mock.get("/course/view.php").respond(200, html=load_fixture("course/ko_weeks.html"))
    async with Client(_server()) as c:
        first = await c.call_tool("get_notice", {"board_cmid": 1199511, "article_id": 1})
        second = await c.call_tool("get_notice", {"board_cmid": 1199511, "article_id": 2})
    _assert_refused(first, load_fixture)
    _assert_refused(second, load_fixture)
    assert article.call_count == 1  # 이미 질의응답으로 확인한 게시판은 게시글을 받지 않는다.


async def test_list_notices_not_logged_in() -> None:
    store.clear()
    async with Client(_server()) as c:
        result = await c.call_tool("list_notices", {})
    assert result.is_error
