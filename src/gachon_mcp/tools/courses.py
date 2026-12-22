"""강좌 도구 (담당: courses 워커)."""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from gachon_mcp.errors import GachonError
from gachon_mcp.parsers.courses import (
    Activity,
    Course,
    CourseOutline,
    parse_course_outline,
    parse_courses,
)
from gachon_mcp.tools._common import client, gachon_tool

TEXT_LIMIT = 2000
"""label 본문과 활동 설명을 자르는 길이(글자 수)."""


def _clip(value: str | None) -> tuple[str | None, bool]:
    if value is None or len(value) <= TEXT_LIMIT:
        return value, False
    return value[:TEXT_LIMIT].rstrip() + "…", True


def _clip_activity(act: Activity) -> Activity:
    text, cut_text = _clip(act.text)
    description, cut_desc = _clip(act.description)
    if not (cut_text or cut_desc):
        return act
    return act.model_copy(update={"text": text, "description": description, "truncated": True})


def select_week(outline: CourseOutline, week: int | None) -> CourseOutline:
    """week를 주면 그 섹션만 남기고, 긴 텍스트를 자른다."""
    sections = outline.sections
    if week is not None:
        sections = [s for s in sections if s.number == week]
        if not sections:
            raise GachonError(f"이 강좌에는 {week}주차가 없습니다.")
    sections = [
        s.model_copy(update={"activities": [_clip_activity(a) for a in s.activities]})
        for s in sections
    ]
    return outline.model_copy(update={"sections": sections})


def register(mcp: MCPServer) -> None:
    """이 모듈의 도구를 등록한다."""

    @mcp.tool()
    @gachon_tool
    async def list_courses(include_non_curricular: bool = True) -> list[Course]:
        """사이버캠퍼스에서 내가 듣는 강좌 목록을 돌려준다.

        다른 도구에 넘길 course_id, 과목명, 학수번호·분반, 학기, 교수, 새 글 여부(has_new)가 있다.
        과목 이름으로 무언가를 찾을 때나 "내 강좌", "이번 학기 과목"을 물을 때 가장 먼저 쓴다.
        include_non_curricular=False면 정규 교과 과정만 남기고 비교과·온라인 수료과정을 뺀다.
        """
        async with client() as c:
            html = await c.get_html("/")
        courses = parse_courses(html)
        if not include_non_curricular:
            courses = [course for course in courses if course.curricular]
        return courses

    @mcp.tool()
    @gachon_tool
    async def get_course_outline(course_id: int, week: int | None = None) -> CourseOutline:
        """한 강좌의 주차별 구성(섹션)을 돌려준다.

        각 주차에는 기간, 이번 주 여부(is_current), 주차 텍스트 공지(notice_text),
        활동 목록이 있다. 활동은 강의자료(ubfile, folder), 과제(assign), 퀴즈(quiz),
        동영상(vod, 지각 기한 late_until 포함), Zoom, 링크(url), 게시판(ubboard),
        텍스트 공지(label, 본문은 text)다.
        게시판(ubboard) 활동에는 board_kind가 있다. notice는 과목공지, qna는 질의응답,
        general은 학생도 글을 쓰는 일반 게시판이다. get_notice는 notice 게시판 글만 연다.
        "이번 주 뭐 해야 해", "3주차 자료", "강의계획/주차별 공지"를 물을 때 쓴다.
        course_id는 list_courses에서 얻는다. week(0=강좌 개요, 1=1주차…)를 주면 그 주차만 돌려준다.
        긴 본문·설명은 2000자에서 잘리고 truncated=True로 표시된다.
        """
        async with client() as c:
            html = await c.get_html("/course/view.php", {"id": course_id})
        return select_week(parse_course_outline(html), week)
