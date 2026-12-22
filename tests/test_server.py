from __future__ import annotations

from pathlib import Path

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.types import TextContent
from pydantic import BaseModel

from gachon_mcp import __version__, cli, server
from gachon_mcp.auth import store
from gachon_mcp.errors import NotLoggedInError
from gachon_mcp.server import TOOL_MODULES, build_server
from gachon_mcp.tools._common import gachon_tool


def _text(result) -> str:
    return "".join(c.text for c in result.content if isinstance(c, TextContent))


async def test_build_server_registers_server_info() -> None:
    mcp = build_server()
    assert isinstance(mcp, MCPServer)
    assert mcp.instructions and "login" in mcp.instructions and "읽기 전용" in mcp.instructions
    names = {t.name for t in await mcp.list_tools()}
    assert "server_info" in names


def test_tool_modules_have_register() -> None:
    import importlib

    for name in TOOL_MODULES:
        module = importlib.import_module(f"gachon_mcp.tools.{name}")
        assert callable(module.register)


async def test_server_info_over_protocol() -> None:
    async with Client(build_server()) as c:
        assert c.instructions is not None and "비공식" in c.instructions
        result = await c.call_tool("server_info", {})
        assert not result.is_error
        assert result.structured_content is not None
        info = result.structured_content
        assert info["version"] == __version__
        assert info["read_only"] is True
        assert info["logged_in"] is False

        store.save_session("test-cookie")
        result = await c.call_tool("server_info", {})
        assert result.structured_content is not None
        assert result.structured_content["logged_in"] is True
        assert "test-cookie" not in _text(result)


class Contact(BaseModel):
    name: str
    phone: str


async def test_gachon_tool_scrubs_and_converts_errors() -> None:
    mcp = MCPServer("t")

    @mcp.tool()
    @gachon_tool
    async def model_tool() -> Contact:
        return Contact(name="a", phone="010-1234-5678")

    @mcp.tool()
    @gachon_tool
    async def list_tool(n: int) -> list[str]:
        return [f"192.168.0.{n}"]

    @mcp.tool()
    @gachon_tool
    async def model_list_tool() -> list[Contact]:
        return [Contact(name="b", phone="01012345678")]

    @mcp.tool()
    @gachon_tool
    async def failing_tool() -> str:
        raise NotLoggedInError()

    async with Client(mcp) as c:
        result = await c.call_tool("model_tool", {})
        assert not result.is_error
        assert result.structured_content == {"name": "a", "phone": "[전화번호]"}

        result = await c.call_tool("list_tool", {"n": 7})
        assert not result.is_error
        assert "[IP]" in _text(result) and "192.168" not in _text(result)

        result = await c.call_tool("model_list_tool", {})
        assert not result.is_error
        assert result.structured_content == {"result": [{"name": "b", "phone": "[전화번호]"}]}

        result = await c.call_tool("failing_tool", {})
        assert result.is_error
        assert _text(result).endswith(NotLoggedInError().user_message)


def test_run_uses_stdio(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake_run(self: MCPServer, transport: str = "stdio", **kw: object) -> None:
        calls.append(transport)

    monkeypatch.setattr(MCPServer, "run", fake_run)
    server.run()
    assert calls == ["stdio"]


# ── CLI ───────────────────────────────────────────────────


def test_cli_status_does_not_print_values(capsys: pytest.CaptureFixture[str]) -> None:
    store.save_session("test-cookie")
    assert cli.main(["status"]) == 0
    out = capsys.readouterr().out
    assert "test-cookie" not in out
    assert "세션: 저장됨" in out and "iCal URL: 없음" in out


def test_cli_logout_clears(capsys: pytest.CaptureFixture[str]) -> None:
    store.save_session("test-cookie")
    assert cli.main(["logout"]) == 0
    assert store.load_session() is None


def test_cli_cache_clear(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # conftest의 autouse fixture가 config.cache_dir를 tmp_path로 돌린다.
    (tmp_path / "materials").mkdir()
    (tmp_path / "materials" / "dummy.json").write_text("{}")
    assert cli.main(["cache", "clear"]) == 0
    assert "1개를 지웠습니다" in capsys.readouterr().out
    assert list((tmp_path / "materials").iterdir()) == []


@pytest.mark.parametrize(("ok", "code"), [(True, 0), (False, 1)])
def test_cli_login_reports_result(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], ok: bool, code: int
) -> None:
    """실제 브라우저를 띄우지 않도록 interactive_login을 가짜로 바꾼다."""
    from gachon_mcp.auth import browser_login
    from gachon_mcp.auth.browser_login import LoginResult

    async def fake_login(timeout_s: float = 300) -> LoginResult:
        return LoginResult(ok=ok, ical_saved=False, message="결과 메시지")

    monkeypatch.setattr(browser_login, "interactive_login", fake_login)
    assert cli.main(["login"]) == code
    out = capsys.readouterr()
    assert "결과 메시지" in (out.out if ok else out.err)
    assert "결과 메시지" not in (out.err if ok else out.out)


def test_cli_default_serves(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[bool] = []
    monkeypatch.setattr(server, "run", lambda: calls.append(True))
    assert cli.main([]) == 0
    assert cli.main(["serve"]) == 0
    assert calls == [True, True]
