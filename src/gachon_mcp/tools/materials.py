"""강의자료 도구 (담당: materials 워커, ADR 0001)."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer


def register(mcp: MCPServer) -> None:
    """이 모듈의 도구를 등록한다. 아직 등록하는 도구가 없다.

    등록할 도구:
    - get_material_text(cmid): 다운로드가 허용된 자료 한 건을 받아
      로컬에서 텍스트로 바꿔 나눠 돌려준다.
    """
