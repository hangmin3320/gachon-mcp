from __future__ import annotations

import httpx
import pytest
import respx
from mcp import Client
from mcp.types import TextContent

from gachon_mcp.auth import browser_login, store
from gachon_mcp.auth.browser_login import LoginResult
from gachon_mcp.server import build_server

COOKIE = "test-cookie"
ICAL = "https://cyber.gachon.ac.kr/calendar/export_execute.php?authtoken=TOKEN"
LOGGED_IN_HTML = '<html><body><a href="/login/logout.php?sesskey=x">로그아웃</a>ok</body></html>'


def _text(result) -> str:
    return "".join(c.text for c in result.content if isinstance(c, TextContent))


async def _status() -> dict[str, object]:
    async with Client(build_server()) as c:
        result = await c.call_tool("auth_status", {})
    assert not result.is_error
    assert result.structured_content is not None
    assert COOKIE not in _text(result)
    assert "TOKEN" not in _text(result)
    return result.structured_content


async def test_tools_registered() -> None:
    names = {t.name for t in await build_server().list_tools()}
    assert {"login", "auth_status"} <= names
    assert "logout" not in names


async def test_auth_status_without_session(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get("/").mock(return_value=httpx.Response(200, text=LOGGED_IN_HTML))
    status = await _status()
    assert status["session_saved"] is False
    assert status["session_valid"] is None
    assert status["ical_saved"] is False
    assert route.call_count == 0


async def test_auth_status_valid(respx_mock: respx.MockRouter) -> None:
    store.save_session(COOKIE)
    store.save_ical_url(ICAL)
    route = respx_mock.get("/").mock(return_value=httpx.Response(200, text=LOGGED_IN_HTML))
    status = await _status()
    assert status == {
        "session_saved": True,
        "session_valid": True,
        "ical_saved": True,
        "message": "로그인 세션이 유효합니다.",
    }
    assert route.call_count == 1


async def test_auth_status_expired(respx_mock: respx.MockRouter) -> None:
    store.save_session(COOKIE)
    respx_mock.get("/").mock(
        return_value=httpx.Response(303, headers={"Location": "/login/index.php"})
    )
    status = await _status()
    assert status["session_saved"] is True
    assert status["session_valid"] is False
    assert status["ical_saved"] is False
    assert "만료" in str(status["message"])


async def test_auth_status_network_error(respx_mock: respx.MockRouter) -> None:
    store.save_session(COOKIE)
    respx_mock.get("/").mock(side_effect=httpx.ConnectError("boom"))
    status = await _status()
    assert status["session_saved"] is True
    assert status["session_valid"] is None


@pytest.mark.parametrize("ok", [True, False])
async def test_login_tool_returns_result(monkeypatch: pytest.MonkeyPatch, ok: bool) -> None:
    calls: list[float] = []

    async def fake_login(timeout_s: float = 300) -> LoginResult:
        calls.append(timeout_s)
        return LoginResult(ok=ok, ical_saved=ok, message="메시지")

    monkeypatch.setattr(browser_login, "interactive_login", fake_login)
    async with Client(build_server()) as c:
        result = await c.call_tool("login", {})
    assert not result.is_error
    assert result.structured_content == {"ok": ok, "ical_saved": ok, "message": "메시지"}
    assert len(calls) == 1


async def test_login_tool_docstring_says_user_logs_in() -> None:
    tools = {t.name: t for t in await build_server().list_tools()}
    description = tools["login"].description or ""
    assert "직접" in description and "브라우저" in description
