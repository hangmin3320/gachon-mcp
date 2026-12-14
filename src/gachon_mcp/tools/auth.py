"""인증 도구 (담당: B1 auth 워커)."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer


def register(mcp: MCPServer) -> None:
    """이 모듈의 도구를 등록한다. 아직 등록하는 도구가 없다.

    등록할 도구:
    - login: 브라우저를 열어 사용자가 직접 로그인하고 세션을 키체인에 저장한다.
    - auth_status: 세션과 iCal URL 저장 여부, 세션 유효 여부를 알려 준다(값은 내보내지 않는다).
    """
