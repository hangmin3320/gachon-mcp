"""공지 도구 (담당: notices 워커)."""

from __future__ import annotations

from typing import Literal

from mcp.server.mcpserver import MCPServer

from gachon_mcp.errors import GachonError, NotLoggedInError, SessionExpiredError
from gachon_mcp.http import CyberCampusClient
from gachon_mcp.parsers.courses import BoardKind, parse_course_outline
from gachon_mcp.parsers.notices import (
    Notice,
    NoticePage,
    parse_article_context,
    parse_course_filter,
    parse_notice,
    parse_notice_list,
)
from gachon_mcp.tools._common import client, gachon_tool

MY_NOTICES_PATH = "/mod/ubboard/my.php"
ARTICLE_PATH = "/mod/ubboard/article.php"
COURSE_PATH = "/course/view.php"

_board_kinds: dict[int, BoardKind] = {}
"""board_cmid → 게시판 종류. 같은 프로세스 안에서만 기억한다(강좌 목차 요청을 줄인다)."""


class NotNoticeBoardError(GachonError):
    """과목공지가 아닌 게시판(질의응답, 일반)이거나 종류를 확인하지 못한 게시판."""

    default_message = (
        "공지 게시판의 글만 열 수 있습니다. "
        "질의응답·일반 게시판에는 다른 학생의 글이 있어 열지 않습니다."
    )


def _remember_boards(html: str) -> None:
    for section in parse_course_outline(html).sections:
        for act in section.activities:
            if act.board_kind is not None:
                _board_kinds[act.cmid] = act.board_kind


async def _ensure_notice_board(c: CyberCampusClient, board_cmid: int, article_html: str) -> None:
    """게시글이 과목공지 게시판의 글이 아니면 NotNoticeBoardError. 확인하지 못해도 거부한다."""
    course_id, page_cmid = parse_article_context(article_html)
    if course_id is None or (page_cmid is not None and page_cmid != board_cmid):
        raise NotNoticeBoardError()
    if board_cmid not in _board_kinds:
        try:
            _remember_boards(await c.get_html(COURSE_PATH, {"id": course_id}))
        except (NotLoggedInError, SessionExpiredError):
            raise
        except GachonError:
            raise NotNoticeBoardError() from None
    if _board_kinds.get(board_cmid) != "notice":
        raise NotNoticeBoardError()


def register(mcp: MCPServer) -> None:
    """공지 도구를 등록한다."""

    @mcp.tool()
    @gachon_tool
    async def list_notices(
        course_id: int | None = None,
        keyword: str | None = None,
        search_in: Literal["subject", "content"] = "subject",
        page: int = 1,
    ) -> NoticePage:
        """수강 중인 모든 강좌의 공지(게시판 `ubboard`) 목록을 최신순으로 가져온다.

        "새 공지 있어?", "OO 과목 공지 보여줘", "시험 관련 공지 찾아줘"처럼 공지를 훑거나
        찾을 때 먼저 쓴다. 각 항목에는 과목명, 학수번호, 제목, 작성자, 작성일, 조회수와
        본문 조회에 필요한 `board_cmid`, `article_id`가 있다. 본문과 첨부 목록은
        `get_notice(board_cmid, article_id)`로 읽는다.

        - course_id: 한 강좌의 공지만 볼 때 강좌 id(`list_courses`의 id). 비우면 전체 강좌.
        - keyword: 검색어. `search_in`이 "subject"면 제목, "content"면 본문에서 찾는다.
        - page: 1부터 시작하는 페이지 번호. 결과의 `last_page`까지 있다.
        """
        if page < 1:
            raise GachonError("page는 1 이상이어야 합니다.")
        params: dict[str, str | int] = {}
        if course_id is not None:
            params["mc"] = course_id
        if keyword:
            params["keyfield"] = search_in
            params["keyword"] = keyword
        if page > 1:
            params["page"] = page
        async with client() as c:
            html = await c.get_html(MY_NOTICES_PATH, params or None)
        result = parse_notice_list(html)
        if course_id is not None:
            # 사이트가 mc 필터를 무시하는 경우에 대비해 학수번호로 한 번 더 거른다.
            code = parse_course_filter(html).get(course_id)
            if code is not None:
                result.items = [i for i in result.items if i.course_code in (None, code)]
        return result

    @mcp.tool()
    @gachon_tool
    async def get_notice(board_cmid: int, article_id: int) -> Notice:
        """공지 한 건의 제목, 작성자, 작성일, 본문, 첨부파일 목록을 가져온다.

        `list_notices` 결과의 `board_cmid`, `article_id`를 그대로 넘긴다. 공지 내용을
        요약하거나 마감·시험 일정 같은 세부 사항을 확인할 때 쓴다. 첨부파일은 이름과
        링크만 돌려주며, 파일 내용은 강의자료 도구로 따로 읽는다.
        과목공지 게시판(`get_course_outline`의 `board_kind="notice"`) 글만 연다.
        질의응답·일반 게시판 글은 다른 학생의 글이라 거부한다.
        열면 사이트의 읽음 표시와 조회수가 바뀔 수 있다.
        """
        if _board_kinds.get(board_cmid, "notice") != "notice":
            raise NotNoticeBoardError()
        async with client() as c:
            html = await c.get_html(ARTICLE_PATH, {"id": board_cmid, "bwid": article_id})
            # 게시판 종류는 게시글의 강좌 목차로만 알 수 있다. 거부하면 받은 본문은 버린다.
            await _ensure_notice_board(c, board_cmid, html)
        return parse_notice(html)
