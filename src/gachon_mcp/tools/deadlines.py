"""마감 도구 (담당: deadlines 워커).

- list_deadlines: iCal + 예정된 일정 기반 마감 목록
- get_assignment(cmid): 과제 설명, 제출 여부, 남은 기한
- list_todo: 마감 목록에서 아직 제출하지 않은 과제만 추린 할 일
- list_quizzes(course_id): 강좌의 퀴즈 목록과 종료 일시
"""

from __future__ import annotations

from datetime import datetime, timedelta

from mcp.server.mcpserver import MCPServer

from gachon_mcp.auth import store
from gachon_mcp.config import TZ
from gachon_mcp.errors import GachonError, NotLoggedInError, SessionExpiredError
from gachon_mcp.http import fetch_ical
from gachon_mcp.parsers.deadlines import (
    Assignment,
    Deadline,
    DeadlineList,
    QuizItem,
    TodoItem,
    TodoList,
    merge_deadlines,
    parse_assignment,
    parse_ical,
    parse_quiz_index,
    parse_upcoming,
)
from gachon_mcp.tools._common import client, gachon_tool

MAX_DAYS = 60
MAX_CHECKS = 20

_DATE_ONLY_NOTE = (
    "date_only=true 항목은 iCal에 날짜만 있어 실제 마감 시각이 start~end 사이 어딘가입니다."
)
_UNCHECKED_KIND_NOTE = {
    "vod": "동영상 시청 여부는 확인하지 않았습니다. 마감만 표시합니다.",
    "quiz": "퀴즈 응시 여부는 확인하지 않았습니다. 마감만 표시합니다.",
    "assign": "과제 번호(cmid)를 몰라 제출 여부를 확인하지 못했습니다.",
    "unknown": "어떤 활동인지 알 수 없어 완료 여부를 확인하지 못했습니다.",
}


def _now() -> datetime:
    """테스트에서 바꿔 끼운다."""
    return datetime.now(TZ)


def _clamp(value: int, low: int, high: int) -> int:
    return max(low, min(high, value))


async def _collect(days: int) -> tuple[list[Deadline], list[str]]:
    """iCal(저장돼 있으면)과 예정된 일정 페이지를 합쳐 지금부터 days일 안의 항목을 마감순으로."""
    notes: list[str] = []
    ical_items: list[Deadline] = []
    ical_url = store.load_ical_url()
    if ical_url:
        try:
            ical_items = parse_ical(await fetch_ical(ical_url))
        except GachonError as exc:
            notes.append(f"iCal을 읽지 못해 일정 페이지만 썼습니다: {exc.user_message}")
        except ValueError:
            notes.append("iCal 형식을 해석하지 못해 일정 페이지만 썼습니다.")
    else:
        notes.append(
            "저장된 iCal URL이 없어 일정 페이지(예정된 이벤트)만 썼습니다. "
            "먼 마감이나 일부 항목이 빠질 수 있습니다."
        )

    upcoming: list[Deadline] = []
    try:
        async with client() as c:
            html = await c.get_html("/calendar/view.php", {"view": "upcoming"})
        upcoming = parse_upcoming(html)
    except GachonError as exc:
        if not ical_items:
            raise
        notes.append(f"일정 페이지를 읽지 못해 iCal만 썼습니다: {exc.user_message}")

    now = _now()
    limit = now + timedelta(days=days)
    items = sorted(
        (d for d in merge_deadlines(ical_items, upcoming) if now <= d.end <= limit),
        key=lambda d: d.end,
    )
    if any(d.date_only for d in items):
        notes.append(_DATE_ONLY_NOTE)
    return items, notes


def register(mcp: MCPServer) -> None:
    @mcp.tool()
    @gachon_tool
    async def list_deadlines(days: int = 14) -> DeadlineList:
        """지금부터 days일(기본 14, 최대 60) 안에 마감되는 과제·퀴즈·동영상·강좌 일정을 마감순으로.

        "이번 주 마감", "다가오는 일정"처럼 마감 시각을 물을 때 쓴다. 제출 여부는 확인하지 않는다.
        아직 안 낸 것만 알고 싶으면 list_todo를 쓴다. kind는 assign, quiz, vod, course_event,
        unknown 중 하나이고, cmid가 있으면 get_assignment(cmid)로 과제 상세를 볼 수 있다.
        """
        items, notes = await _collect(_clamp(days, 1, MAX_DAYS))
        return DeadlineList(deadlines=items, notes=notes)

    @mcp.tool()
    @gachon_tool
    async def get_assignment(cmid: int) -> Assignment:
        """과제 하나의 설명, 제출·채점 여부, 마감 일시, 남은 기한, 성적·피드백.

        내 제출 파일은 개수(file_count)와 확장자(file_types)만 돌려준다. 파일명은 학번·이름을
        담는 경우가 많아 돌려주지 않는다. intro_files는 교수가 올린 과제 안내 파일 이름이다.

        cmid는 list_deadlines, list_todo, 강좌 페이지에서 얻은 과제 번호다.
        timing은 early(일찍 제출), on_time, late(지각 제출), overdue(마감 지남·미제출),
        open(마감 전) 중 하나다. 조교·교수로 들어간 강좌면 role이 grader이고, 학생 상태 대신
        grader_summary(대상자 수, 제출 수, 채점 필요 수)만 돌려준다.
        """
        async with client() as c:
            html = await c.get_html("/mod/assign/view.php", {"id": cmid})
        return parse_assignment(html, now=_now())

    @mcp.tool()
    @gachon_tool
    async def list_todo(days: int = 14, max_checks: int = 10) -> TodoList:
        """지금부터 days일 안에 마감되는 항목 중 아직 하지 않은 일을 마감순으로.

        "뭐 남았어?", "안 낸 과제 있어?"처럼 할 일을 물을 때 쓴다. 과제는 마감이 가까운 순으로
        최대 max_checks개(기본 10, 최대 20)까지 페이지를 열어 미제출인 것만 남긴다
        (status=not_submitted). 동영상·퀴즈·종류를 모르는 항목은 완료 여부를 확인하지 못해
        status=unchecked_kind로, 조회 상한을 넘은 과제는 unchecked_limit로 마감만 표시한다.
        """
        deadlines, notes = await _collect(_clamp(days, 1, MAX_DAYS))
        limit = _clamp(max_checks, 0, MAX_CHECKS)
        candidates = [d for d in deadlines if d.kind != "course_event"]
        to_check: list[int] = []
        for d in candidates:
            if d.kind == "assign" and d.cmid is not None and d.cmid not in to_check:
                to_check.append(d.cmid)
        to_check = to_check[:limit]

        results: dict[int, Assignment | GachonError] = {}
        if to_check:
            async with client() as c:
                for cmid in to_check:
                    try:
                        html = await c.get_html("/mod/assign/view.php", {"id": cmid})
                    except (NotLoggedInError, SessionExpiredError):
                        raise
                    except GachonError as exc:
                        results[cmid] = exc
                        continue
                    results[cmid] = parse_assignment(html, now=_now())

        todo = TodoList(items=[], checked=len(results), notes=notes)
        seen: set[int] = set()
        for d in candidates:
            base = {
                "title": d.title,
                "course": d.course,
                "due": d.end,
                "date_only": d.date_only,
                "kind": d.kind,
                "cmid": d.cmid,
                "url": d.url,
            }
            if d.kind != "assign" or d.cmid is None:
                todo.items.append(
                    TodoItem(**base, status="unchecked_kind", note=_UNCHECKED_KIND_NOTE[d.kind])
                )
                continue
            if d.cmid in seen:
                continue
            seen.add(d.cmid)
            result = results.get(d.cmid)
            if result is None:
                todo.items.append(
                    TodoItem(
                        **base,
                        status="unchecked_limit",
                        note="조회 수 상한(max_checks) 때문에 제출 여부를 확인하지 않았습니다.",
                    )
                )
            elif isinstance(result, GachonError):
                todo.items.append(
                    TodoItem(**base, status="unchecked_error", note=result.user_message)
                )
            elif result.role == "grader":
                todo.skipped_grader += 1
            elif result.submitted:
                todo.skipped_submitted += 1
            else:
                if result.due is not None:
                    base["due"] = result.due
                todo.items.append(
                    TodoItem(
                        **base,
                        status="not_submitted",
                        time_remaining_text=result.time_remaining_text,
                    )
                )
        todo.items.sort(key=lambda i: i.due)
        return todo

    @mcp.tool()
    @gachon_tool
    async def list_quizzes(course_id: int) -> list[QuizItem]:
        """강좌 하나의 퀴즈 목록(주차, 이름, cmid, 종료 일시, 성적).

        특정 강좌의 퀴즈나 퀴즈 마감을 물을 때 쓴다. course_id는 강좌 목록에서 얻은 강좌 번호다.
        응시 여부는 확인하지 않는다.
        """
        async with client() as c:
            html = await c.get_html("/mod/quiz/index.php", {"id": course_id})
        return parse_quiz_index(html)
