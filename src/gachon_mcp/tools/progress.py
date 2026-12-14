"""학습 진도·성적 도구 (담당: progress 워커)."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer


def register(mcp: MCPServer) -> None:
    """이 모듈의 도구를 등록한다. 아직 등록하는 도구가 없다.

    등록할 도구:
    - get_progress(course_id): 주차별 VOD 출석 요구·인정 시간(개인정보 표와 IP 제거).
    - get_grades(course_id): 본인 성적 항목.
    """
