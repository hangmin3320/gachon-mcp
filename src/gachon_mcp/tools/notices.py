"""공지 도구 (담당: notices 워커)."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer


def register(mcp: MCPServer) -> None:
    """이 모듈의 도구를 등록한다. 아직 등록하는 도구가 없다.

    등록할 도구:
    - list_notices: 전체 강좌 공지 목록(`ubboard/my.php`).
    - get_notice: 게시글 본문과 첨부 목록.
    """
