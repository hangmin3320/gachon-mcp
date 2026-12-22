from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime

import pytest

from gachon_mcp.config import TZ
from gachon_mcp.errors import ParseError
from gachon_mcp.parsers.courses import (
    Activity,
    CourseOutline,
    parse_course_outline,
    parse_courses,
)

Load = Callable[[str], str]


def _outline(load_fixture: Load, name: str) -> CourseOutline:
    return parse_course_outline(load_fixture(f"course/{name}.html"), year=2026)


def _activity(outline: CourseOutline, cmid: int) -> Activity:
    for section in outline.sections:
        for act in section.activities:
            if act.cmid == cmid:
                return act
    raise AssertionError(f"cmid {cmid} 없음")


def _dt(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S").replace(tzinfo=TZ)


# ── 홈 강좌 목록 ──────────────────────────────────────────


def test_home_courses(load_fixture: Load) -> None:
    courses = parse_courses(load_fixture("dashboard/home.html"))
    assert len(courses) == 10
    assert {c.category for c in courses} == {"교과 과정", "비교과 과정", "온라인 수료과정"}
    assert sum(c.curricular for c in courses) == 8
    assert len({c.course_id for c in courses}) == 10


def test_home_course_without_semester(load_fixture: Load) -> None:
    courses = {c.course_id: c for c in parse_courses(load_fixture("dashboard/home.html"))}
    seminar = courses[121692]
    assert seminar.category == "비교과 과정"
    assert seminar.semester is None
    assert not seminar.curricular
    # 제목 앞의 괄호는 학수번호로 오인하지 않는다.
    assert seminar.title.startswith("(신·편입생)가천인세미나")
    assert seminar.course_code is None and seminar.section is None


def test_home_course_code_and_new_badge(load_fixture: Load) -> None:
    courses = {c.course_id: c for c in parse_courses(load_fixture("dashboard/home.html"))}
    ai = courses[124870]
    assert ai.title == "AI 프로그래밍입문"
    assert ai.course_code == "90004" and ai.section == "001"
    assert ai.semester == "2026-2"
    assert ai.has_new
    assert ai.url == "https://cyber.gachon.ac.kr/course/view.php?id=124870"
    assert sum(c.has_new for c in courses.values()) == 1


def test_home_multiple_professors(load_fixture: Load) -> None:
    courses = {c.course_id: c for c in parse_courses(load_fixture("dashboard/home.html"))}
    assert courses[125658].professors == ["인물G", "인물H", "인물I"]
    assert courses[122726].professors == ["인물C"]


def test_home_without_courses_is_empty() -> None:
    assert parse_courses("<html><body><div id='region-main'></div></body></html>") == []
    html = "<html><body><div id='region-main'><ul class='my-course-lists'></ul></div></body></html>"
    assert parse_courses(html) == []


def test_home_without_main_region_raises() -> None:
    with pytest.raises(ParseError):
        parse_courses("<html><body><p>다른 페이지</p></body></html>")


# ── 강좌 주차 구성 ────────────────────────────────────────


@pytest.mark.parametrize("name", ["ko_weeks", "en_weeks_folder", "ko_labels", "ko_mixed"])
def test_sections_deduplicated_and_sorted(load_fixture: Load, name: str) -> None:
    outline = _outline(load_fixture, name)
    assert outline.format == "ubsweeks"
    assert [s.number for s in outline.sections] == list(range(16))
    assert [s.number for s in outline.sections if s.is_current] == [15]
    cmids = [a.cmid for s in outline.sections for a in s.activities]
    assert len(cmids) == len(set(cmids))


def test_ko_weeks_sections(load_fixture: Load) -> None:
    outline = _outline(load_fixture, "ko_weeks")
    assert outline.course_id == 124870
    s0, s3 = outline.sections[0], outline.sections[3]
    assert s0.title == "강좌 개요" and s0.start is None and s0.end is None
    assert s3.title == "3주차 [9월15일 - 9월21일]"
    assert (s3.start, s3.end) == (date(2026, 9, 15), date(2026, 9, 21))
    s5 = outline.sections[5]
    assert (s5.start, s5.end) == (date(2026, 9, 29), date(2026, 10, 5))


def test_ko_weeks_summary_text(load_fixture: Load) -> None:
    outline = _outline(load_fixture, "ko_weeks")
    assert outline.sections[15].notice_text == "수업시간에 기말고사"
    assert outline.sections[8].notice_text.startswith("중간고사\n")
    assert "늦지 않게 참석하세요." in outline.sections[8].notice_text
    assert outline.sections[1].notice_text == ""


def test_ko_weeks_activities(load_fixture: Load) -> None:
    outline = _outline(load_fixture, "ko_weeks")
    board = outline.sections[0].activities[0]
    assert (board.cmid, board.type, board.name) == (1199510, "ubboard", "과목공지")
    assert board.url == "https://cyber.gachon.ac.kr/mod/ubboard/view.php?id=1199510"

    hw1 = _activity(outline, 1219697)
    assert (hw1.type, hw1.name) == ("assign", "HW1")
    assert hw1.start == _dt("2026-09-10 00:00:00")
    assert hw1.end == _dt("2026-09-18 00:00:00")
    assert hw1.late_until is None
    assert hw1.description and "Colab" in hw1.description

    pdf = _activity(outline, 1208171)
    assert (pdf.type, pdf.name, pdf.info) == ("ubfile", "00과목 소개", "815.3KB")
    assert pdf.start is None and pdf.end is None


def test_en_weeks_folder_and_vod(load_fixture: Load) -> None:
    outline = _outline(load_fixture, "en_weeks_folder")
    assert outline.sections[0].title == "Course Summary"
    board = outline.sections[0].activities[0]
    assert board.name == "Class Announcements"

    folder = _activity(outline, 1204523)
    assert (folder.type, folder.name) == ("folder", "Lecture for Sep. 01 & 03")
    assert folder.url == "https://cyber.gachon.ac.kr/mod/folder/view.php?id=1204523"
    assert folder.description and "decision tree" in folder.description

    vod = _activity(outline, 1226424)
    assert (vod.type, vod.name) == ("vod", "Lecture for Sep. 22")
    assert vod.start == _dt("2026-09-21 00:00:00")
    assert vod.end == _dt("2026-09-27 23:59:00")
    assert vod.late_until is None
    assert vod.info and vod.info.endswith("34:58")

    assign = _activity(outline, 1219187)
    assert assign.name == "Programming Homework 1"
    assert assign.end == _dt("2026-09-21 14:00:00")


def test_ko_labels_text(load_fixture: Load) -> None:
    outline = _outline(load_fixture, "ko_labels")
    labels = [a for s in outline.sections for a in s.activities if a.type == "label"]
    assert len(labels) == 18
    assert all(a.text and a.url is None and a.name for a in labels)
    first = _activity(outline, 1214628)
    assert (
        first.text == "9/7 월요일 첫 수업은 매우 중요합니다.\n모든 학생은 반드시 출석하기 바랍니다."
    )
    assert first.name == "9/7 월요일 첫 수업은 매우 중요합니다."

    report = _activity(outline, 1214629)
    assert report.type == "assign"
    assert report.name == "[제출함] 제안발표자료 / 발표동영상"
    assert report.text is None


def test_ko_mixed_zoom_url(load_fixture: Load) -> None:
    outline = _outline(load_fixture, "ko_mixed")
    zoom = _activity(outline, 1212244)
    assert (zoom.type, zoom.name) == ("zoom", "제1강 오리엔테이션")
    # 설명 안에 중첩된 다른 활동의 링크가 아니라 바깥 활동의 링크를 쓴다.
    assert zoom.url == "https://cyber.gachon.ac.kr/mod/zoom/view.php?id=1212244"
    assert zoom.description and "1. 강의 및 교수 소개" in zoom.description

    url = _activity(outline, 1213926)
    assert (url.type, url.name) == ("url", "[수업동영상] 제1강 오리엔테이션")
    assert url.description and "출석에 반영하지 않습니다" in url.description


def test_ko_mixed_vod_late_and_quiz(load_fixture: Load) -> None:
    outline = _outline(load_fixture, "ko_mixed")
    vod = _activity(outline, 1222467)
    assert vod.type == "vod"
    assert vod.start == _dt("2026-09-08 00:00:00")
    assert vod.end == _dt("2026-09-14 23:59:59")
    assert vod.late_until == _dt("2026-09-21 23:59:59")

    quiz = _activity(outline, 1242912)
    assert (quiz.type, quiz.name) == ("quiz", "제8강 중간고사")
    assert quiz.start == _dt("2026-10-23 09:00:00")
    assert quiz.end == _dt("2026-10-23 09:30:00")


# ── 날짜 추정 ─────────────────────────────────────────────


def _section_html(title: str) -> str:
    return (
        '<html><body class="format-weeks course-7"><div id="region-main"><ul>'
        f'<li id="section-1" class="section main"><h3 class="sectionname">{title}</h3>'
        '<div class="content"><div class="summary"></div></div></li></ul></div></body></html>'
    )


@pytest.mark.parametrize(
    ("title", "start", "end"),
    [
        ("Week 3 [September 15 - September 21]", date(2026, 9, 15), date(2026, 9, 21)),
        ("15 September - 21 September", date(2026, 9, 15), date(2026, 9, 21)),
        ("1주차 [12월29일 - 1월04일]", date(2026, 12, 29), date(2027, 1, 4)),
        ("특강", None, None),
    ],
)
def test_section_date_formats(title: str, start: date | None, end: date | None) -> None:
    outline = parse_course_outline(_section_html(title), year=2026)
    assert outline.course_id == 7 and outline.format == "weeks"
    section = outline.sections[0]
    assert (section.start, section.end) == (start, end)
    assert not section.is_current


def test_section_year_guessed_from_today() -> None:
    html = _section_html("1주차 [9월01일 - 9월07일]")
    assert parse_course_outline(html, today=date(2026, 12, 14)).sections[0].start == date(
        2026, 9, 1
    )
    # 1월에 지난 2학기를 보면 작년으로 본다.
    assert parse_course_outline(html, today=date(2027, 1, 20)).sections[0].start == date(2026, 9, 1)


def test_outline_without_sections_raises() -> None:
    with pytest.raises(ParseError):
        parse_course_outline("<html><body><div id='region-main'></div></body></html>")


def _multi_section_html(*titles: str) -> str:
    items = "".join(
        f'<li id="section-{i}" class="section main"><h3 class="sectionname">{t}</h3></li>'
        for i, t in enumerate(titles, start=1)
    )
    return f'<html><body><div id="region-main"><ul>{items}</ul></div></body></html>'


@pytest.mark.parametrize(
    ("today", "expected_year"),
    [
        (date(2026, 12, 14), 2026),  # 지난 1학기를 12월에 본다
        (date(2026, 2, 20), 2026),  # 개강 직전
        (date(2026, 4, 1), 2026),  # 학기 중
    ],
)
def test_spring_semester_year_is_consistent(today: date, expected_year: int) -> None:
    html = _multi_section_html("1주차 [3월02일 - 3월08일]", "16주차 [6월15일 - 6월21일]")
    sections = parse_course_outline(html, today=today).sections
    assert [s.start for s in sections] == [
        date(expected_year, 3, 2),
        date(expected_year, 6, 15),
    ]


def test_fall_semester_viewed_next_spring() -> None:
    html = _multi_section_html("1주차 [9월01일 - 9월07일]", "15주차 [12월08일 - 12월14일]")
    sections = parse_course_outline(html, today=date(2027, 5, 10)).sections
    assert [s.start for s in sections] == [date(2026, 9, 1), date(2026, 12, 8)]


def test_winter_session_rolls_over_without_year() -> None:
    html = _multi_section_html(
        "1주차 [12월22일 - 12월28일]",
        "2주차 [12월29일 - 1월04일]",
        "3주차 [1월05일 - 1월11일]",
    )
    sections = parse_course_outline(html, today=date(2027, 1, 6)).sections
    assert [(s.start, s.end) for s in sections] == [
        (date(2026, 12, 22), date(2026, 12, 28)),
        (date(2026, 12, 29), date(2027, 1, 4)),
        (date(2027, 1, 5), date(2027, 1, 11)),
    ]


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("ko_weeks", {1199510: "notice", 1199511: "qna"}),
        ("en_weeks_folder", {1190154: "notice", 1190155: "qna"}),
        # mod_icon/ubboard와 테마 기본 아이콘(ubboard/.../icon)은 일반 게시판이다.
        ("ko_labels", {1189765: "notice", 1189766: "qna", 1200378: "general", 1214630: "general"}),
        ("ko_mixed", {1212242: "notice", 1212243: "qna", 1262542: "general"}),
    ],
)
def test_board_kind_from_icon(load_fixture: Load, name: str, expected: dict[int, str]) -> None:
    outline = _outline(load_fixture, name)
    boards = {
        a.cmid: a.board_kind for s in outline.sections for a in s.activities if a.type == "ubboard"
    }
    assert boards == expected
    others = [a for s in outline.sections for a in s.activities if a.type != "ubboard"]
    assert others and all(a.board_kind is None for a in others)
