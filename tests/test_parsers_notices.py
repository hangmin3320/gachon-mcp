from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime

from gachon_mcp.config import TZ
from gachon_mcp.parsers.notices import (
    parse_article_context,
    parse_course_filter,
    parse_notice,
    parse_notice_list,
)

Load = Callable[[str], str]


def test_notice_list_rows(load_fixture: Load) -> None:
    page = parse_notice_list(load_fixture("notices/my.html"))
    assert len(page.items) == 15
    first = page.items[0]
    assert first.number == 66
    assert first.course_title == "P-실무프로젝트"
    assert first.course_code == "90005_001"
    assert first.title == "팀원평가 (12/11~12/16)"
    assert first.author == "인물N"
    assert first.posted == date(2026, 12, 10)
    assert first.views == 57
    assert first.board_cmid == 1207248
    assert first.article_id == 1181706
    assert first.url.startswith("https://cyber.gachon.ac.kr/mod/ubboard/article.php?")
    assert [i.number for i in page.items] == list(range(66, 51, -1))


def test_notice_list_title_keeps_inner_brackets(load_fixture: Load) -> None:
    page = parse_notice_list(load_fixture("notices/my.html"))
    by_id = {i.article_id: i for i in page.items}
    item = by_id[1177642]
    assert item.course_title == "P-실무프로젝트"
    assert item.title == "[P-실무프로젝트] 최종평가 일정 및 강의실"
    assert by_id[1172631].course_title == "지성학Ⅱ"
    assert by_id[1172631].views == 1367


def test_notice_list_paging(load_fixture: Load) -> None:
    page = parse_notice_list(load_fixture("notices/my.html"))
    assert page.page == 1
    assert page.last_page == 5
    assert page.total == 66


def test_notice_list_paging_falls_back_to_pagination(load_fixture: Load) -> None:
    html = load_fixture("notices/my.html").replace('class="tp"', 'class="tp-removed"')
    page = parse_notice_list(html)
    assert page.page == 1
    assert page.last_page == 5


def test_notice_list_english_headers_without_colgroup(load_fixture: Load) -> None:
    html = load_fixture("notices/my.html")
    start, end = html.index("<colgroup>"), html.index("</colgroup>") + len("</colgroup>")
    html = html[:start] + html[end:]
    # 열 순서를 바꿔 라벨로 판정하는지 확인한다: 작성일과 조회수 헤더 위치를 맞바꾼다.
    for ko, en in [("번호", "No"), ("제목", "Subject"), ("작성자", "Writer")]:
        html = html.replace(f'<th class="header">{ko}</th>', f'<th class="header">{en}</th>')
    html = html.replace('<th class="header">작성일</th>', '<th class="header">Views</th>', 1)
    html = html.replace('<th class="header">조회수</th>', '<th class="header">Date</th>', 1)
    page = parse_notice_list(html)
    first = page.items[0]
    assert first.number == 66
    assert first.author == "인물N"
    # 헤더만 바꿨으므로 Views 열(4번째)에는 날짜가, Date 열(5번째)에는 조회수가 있다.
    assert first.posted is None
    assert first.views == 2026


def test_notice_list_course_without_code() -> None:
    html = """<table class="ubboard_table"><thead><tr><th>No</th><th>Subject</th>
    <th>Writer</th><th>Date</th><th>Views</th></tr></thead><tbody><tr>
    <td>3</td><td><a href="/mod/ubboard/article.php?id=10&amp;bwid=20">
    <strong>[비교과 프로그램]</strong> 안내</a></td><td>인물A</td><td>2026-01-02</td><td>7</td>
    </tr></tbody></table>"""
    page = parse_notice_list(html)
    item = page.items[0]
    assert item.course_title == "비교과 프로그램"
    assert item.course_code is None
    assert item.title == "안내"
    assert item.url == "https://cyber.gachon.ac.kr/mod/ubboard/article.php?id=10&bwid=20"
    assert item.posted == date(2026, 1, 2)
    assert page.page == 1 and page.last_page is None


def test_notice_list_empty() -> None:
    page = parse_notice_list("<div id='region-main'></div>")
    assert page.items == []


def test_course_filter(load_fixture: Load) -> None:
    options = parse_course_filter(load_fixture("notices/my.html"))
    assert options[125658] == "90005_001"
    assert options[121703] is None
    assert len(options) == 10


def test_notice_article(load_fixture: Load) -> None:
    notice = parse_notice(load_fixture("notices/article_attachment.html"))
    assert notice.title == "시험 응시 및 (AI등)부정행위 방지 유의사항"
    assert notice.author == "인물F"
    assert notice.posted == datetime(2026, 12, 4, 12, 3, tzinfo=TZ)
    assert notice.body == "본문 예시 텍스트입니다. 실제 내용은 익명화로 제거되었습니다."
    assert len(notice.attachments) == 1
    att = notice.attachments[0]
    assert att.name == "[학생용] 유의사항.pdf"
    assert att.url.startswith("https://cyber.gachon.ac.kr/pluginfile.php/1575907/mod_ubboard/")
    assert att.size is None


def test_notice_author_has_no_number(load_fixture: Load) -> None:
    notice = parse_notice(load_fixture("notices/article_attachment.html"))
    assert "(" not in notice.author
    assert "작성자" not in notice.author
    assert ":" not in notice.author


def test_notice_body_keeps_line_breaks() -> None:
    html = """<div class="ubboard_view"><div class="subject"><h3>T</h3></div>
    <div class="info"><div class="writer"><span class="title">Writer</span> : Prof (123)</div>
    <div class="date"><span class="title">Date</span> : 2026-03-02 09:00</div></div>
    <div class="content"><div class="text_to_html"><p>첫 줄<br>둘째 줄</p><p>셋째   문단</p>
    <ul><li>항목1</li><li>항목2</li></ul></div></div></div>"""
    notice = parse_notice(html)
    assert notice.author == "Prof"
    assert notice.posted == datetime(2026, 3, 2, 9, 0, tzinfo=TZ)
    assert notice.body == "첫 줄\n둘째 줄\n\n셋째 문단\n\n항목1\n\n항목2"
    assert notice.attachments == []


def test_article_context_from_body_class(load_fixture: Load) -> None:
    html = load_fixture("notices/article_attachment.html")
    assert parse_article_context(html) == (124870, 1199510)
    assert parse_article_context("<html><body class='path-mod'></body></html>") == (None, None)
