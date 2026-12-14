"""강좌 도구 (담당: courses 워커)."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer


def register(mcp: MCPServer) -> None:
    """이 모듈의 도구를 등록한다. 아직 등록하는 도구가 없다.

    등록할 도구:
    - list_courses: 수강 중인 강좌 목록.
    - get_course_outline(course_id): 주차별 섹션, 텍스트 공지, 활동 목록.
    """
