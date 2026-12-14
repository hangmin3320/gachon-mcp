"""MCP 서버 조립 (계약 파일).

워커는 이 파일을 고치지 않는다. 자기 `tools/<m>.py`의 `register()` 안에서 도구를 등록한다.
"""

from __future__ import annotations

import importlib

from mcp.server.mcpserver import MCPServer

from gachon_mcp import __version__
from gachon_mcp.auth import store

TOOL_MODULES = ("auth", "courses", "notices", "deadlines", "materials", "progress")

INSTRUCTIONS = """\
가천대학교 사이버캠퍼스(cyber.gachon.ac.kr)의 비공식 MCP 서버입니다.
학교가 만들거나 승인한 도구가 아닙니다.
- 읽기 전용입니다. 과제 제출, 글쓰기, 출석 조작 같은 쓰기 동작은 하지 않습니다.
- 사용자 PC에서만 동작하고, 비밀번호를 받지 않습니다. 로그인 세션은 OS 키체인에만 저장합니다.
- 처음 쓰거나 "로그인이 필요합니다", "세션이 만료되었습니다" 오류가 나오면
  login 도구를 먼저 실행하세요.
- 학교 서버 부하를 줄이기 위해 요청 간격을 제한합니다. 필요한 것만 조회하세요.
"""

READ_ONLY_NOTICE = "읽기 전용 비공식 도구입니다. 사이버캠퍼스에 아무것도 쓰거나 제출하지 않습니다."


def build_server() -> MCPServer:
    mcp = MCPServer("gachon-mcp", instructions=INSTRUCTIONS, version=__version__)

    @mcp.tool()
    async def server_info() -> dict[str, object]:
        """서버 버전, 읽기 전용 안내, 로그인 세션 저장 여부를 알려 준다."""
        return {
            "version": __version__,
            "read_only": True,
            "notice": READ_ONLY_NOTICE,
            "logged_in": store.load_session() is not None,
        }

    for name in TOOL_MODULES:
        module = importlib.import_module(f"gachon_mcp.tools.{name}")
        module.register(mcp)
    return mcp


def run() -> None:
    """stdio로 서버를 실행한다."""
    build_server().run("stdio")
