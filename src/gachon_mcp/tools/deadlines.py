"""마감 도구 (담당: deadlines 워커)."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer


def register(mcp: MCPServer) -> None:
    """이 모듈의 도구를 등록한다. 아직 등록하는 도구가 없다.

    등록할 도구:
    - list_deadlines: iCal/예정된 일정 기반 마감 목록.
    - get_assignment(cmid): 과제 설명, 제출 여부, 남은 기한.
    - list_todo: 마감 목록과 제출 여부를 합친 남은 할 일.
    - list_quizzes(course_id): 퀴즈 목록과 마감.
    """
