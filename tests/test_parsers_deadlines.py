from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

import pytest

from gachon_mcp.config import TZ
from gachon_mcp.parsers.deadlines import (
    merge_deadlines,
    norm_title,
    parse_assignment,
    parse_ical,
    parse_quiz_index,
    parse_upcoming,
    parse_vod_index,
)

Load = Callable[[str], str]
NOW = datetime(2026, 12, 14, 20, 14, tzinfo=TZ)


def kst(*args: int) -> datetime:
    return datetime(*args, tzinfo=TZ)  # type: ignore[misc]


# ── 과제 ───────────────────────────────────────────────────

ASSIGN_CASES = [
    # 파일, submitted, graded, timing, due, role
    ("assign_ko_submitted.html", True, False, "open", kst(2026, 12, 14, 23, 59), "student"),
    ("assign_ko_onlinetext_graded.html", True, True, "early", kst(2026, 12, 4, 9, 0), "student"),
    ("assign_en_graded_early.html", True, True, "early", kst(2026, 9, 21, 14, 0), "student"),
    ("assign_en_noattempt_overdue.html", False, True, "overdue", kst(2026, 11, 27), "student"),
    ("assign_en_group.html", True, True, "early", kst(2026, 11, 20, 14, 0), "student"),
    ("assign_ko_grader_summary.html", None, None, None, kst(2026, 12, 15), "grader"),
]


@pytest.mark.parametrize(("name", "submitted", "graded", "timing", "due", "role"), ASSIGN_CASES)
def test_parse_assignment_status(
    load_fixture: Load,
    name: str,
    submitted: bool | None,
    graded: bool | None,
    timing: str | None,
    due: datetime,
    role: str,
) -> None:
    a = parse_assignment(load_fixture(f"deadlines/{name}"), now=NOW)
    assert a.submitted is submitted
    assert a.graded is graded
    assert a.timing == timing
    assert a.due == due
    assert a.role == role
    assert a.title
    assert a.cmid is not None


def test_assignment_details_en_graded_early(load_fixture: Load) -> None:
    a = parse_assignment(load_fixture("deadlines/assign_en_graded_early.html"), now=NOW)
    assert a.title == "Programming Homework 1"
    assert a.intro == "- Classification models"
    # 내 제출 파일은 개수와 형식만. 과제 설명 첨부는 intro_files로 따로 둔다.
    assert (a.file_count, a.file_types) == (2, ["docx", "py"])
    dumped = a.model_dump_json()
    assert "PHW1_Report" not in dumped and "phw1.py" not in dumped
    assert a.intro_files == ["2026-ML-PHW1.pptx", "Grading Criteria for Programming Homework 1.pdf"]
    assert a.last_modified == kst(2026, 9, 21, 13, 55)
    assert a.time_remaining_text is not None and "early" in a.time_remaining_text
    assert a.attempt_text is not None and "attempt 1" in a.attempt_text
    assert a.grade == "40.00 / 40.00"
    assert a.grade_feedback is not None
    # 채점자 이름은 담지 않는다.
    assert "인물" not in a.model_dump_json()
    assert a.group is None


def test_assignment_group_and_ko_fields(load_fixture: Load) -> None:
    group = parse_assignment(load_fixture("deadlines/assign_en_group.html"), now=NOW)
    assert group.group == "Team1"
    assert (group.file_count, group.file_types) == (1, ["zip"])
    assert "Team1_source_description" not in group.model_dump_json()

    ko = parse_assignment(load_fixture("deadlines/assign_ko_submitted.html"), now=NOW)
    assert ko.time_remaining_text == "3 시간 45 분"
    assert ko.last_modified == kst(2026, 12, 14, 15, 23)
    assert ko.attempt_text is not None and "시도 1" in ko.attempt_text
    assert (ko.file_count, ko.file_types) == (1, ["pdf"])
    assert ko.grade is None and ko.grade_feedback is None
    # 제출 파일 링크(href)는 담지 않는다.
    assert "pluginfile" not in ko.model_dump_json()

    online = parse_assignment(load_fixture("deadlines/assign_ko_onlinetext_graded.html"), now=NOW)
    assert (online.file_count, online.file_types) == (0, [])
    assert online.grade == "92.00 / 100.00"
    assert "인물" not in online.model_dump_json()


def test_assignment_noattempt(load_fixture: Load) -> None:
    a = parse_assignment(load_fixture("deadlines/assign_en_noattempt_overdue.html"), now=NOW)
    assert a.last_modified is None  # "-"
    assert (a.file_count, a.file_types) == (0, [])
    assert a.time_remaining_text is not None and "overdue" in a.time_remaining_text
    assert "인물" not in a.model_dump_json()


def test_assignment_timing_without_class_after_due(load_fixture: Load) -> None:
    html = load_fixture("deadlines/assign_ko_submitted.html")
    later = kst(2026, 12, 15, 1, 0)
    assert parse_assignment(html, now=later).timing == "on_time"


def test_grader_summary_has_only_counts(load_fixture: Load) -> None:
    a = parse_assignment(load_fixture("deadlines/assign_ko_grader_summary.html"), now=NOW)
    assert a.role == "grader"
    assert a.grader_summary is not None
    assert a.grader_summary.model_dump() == {
        "participants": 79,
        "submitted": 0,
        "needs_grading": 0,
    }
    assert (a.file_count, a.file_types) == (0, [])
    assert a.last_modified is None and a.attempt_text is None and a.group is None
    assert a.grade is None and a.grade_feedback is None
    assert a.time_remaining_text == "3 시간 46 분"
    dumped = a.model_dump_json()
    assert "action=grading" not in dumped  # 채점 화면 링크를 담지 않는다
    assert "user/view.php" not in dumped


# ── iCal ───────────────────────────────────────────────────


def test_parse_ical(load_fixture: Load) -> None:
    events = parse_ical(load_fixture("deadlines/calendar_monthnow.ics"))
    assert len(events) == 7
    for e in events:
        assert e.source == "ical"
        assert e.start.utcoffset() == kst(2026, 1, 1).utcoffset()
        assert e.end.utcoffset() == e.start.utcoffset()
        assert e.course is not None and "\\" not in e.course
        assert e.kind == "unknown"

    timed = events[0]
    assert timed.title == "제14강 기말고사 리뷰 & 한 학기의 마무리"
    assert not timed.date_only
    assert (timed.start, timed.end) == (kst(2026, 12, 4, 9), kst(2026, 12, 4, 11))
    assert timed.course == "영화감상 및 비평(2026년도, 2학기, 10605, 003)"

    # 날짜만 있는 이벤트는 UTC 날짜다: KST 09:00 ~ 다음 날 09:00
    report = events[5]
    assert report.title == "[제출함] 최종 레포트"
    assert report.date_only
    assert (report.start, report.end) == (kst(2026, 12, 14, 9), kst(2026, 12, 15, 9))


def test_parse_ical_kind_from_url_and_summary() -> None:
    ics = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\n"
        "BEGIN:VEVENT\r\nUID:1@x\r\nSUMMARY:HW\r\n"
        "URL:https://cyber.gachon.ac.kr/mod/assign/view.php?id=42\r\n"
        "DTSTART:20261220T145900Z\r\nDTEND:20261220T145900Z\r\nEND:VEVENT\r\n"
        "BEGIN:VEVENT\r\nUID:2@x\r\nSUMMARY:Quiz 1 (Quiz closes)\r\n"
        "DTSTART:20261221T145900Z\r\nEND:VEVENT\r\n"
        "END:VCALENDAR\r\n"
    )
    hw, quiz = parse_ical(ics)
    assert (hw.kind, hw.cmid) == ("assign", 42)
    assert hw.end == kst(2026, 12, 20, 23, 59)
    assert quiz.kind == "quiz" and quiz.cmid is None
    assert quiz.end == quiz.start


# ── 예정된 일정 ─────────────────────────────────────────────


def test_parse_upcoming(load_fixture: Load) -> None:
    events = parse_upcoming(load_fixture("deadlines/calendar_upcoming.html"))
    assert len(events) == 5
    assert all(e.source == "upcoming" for e in events)
    vods = [e for e in events if e.kind == "vod"]
    assert len(vods) == 3
    assert vods[0].cmid == 1126065
    assert (vods[0].start, vods[0].end) == (kst(2026, 3, 12), kst(2026, 12, 31, 23, 59))

    report = next(e for e in events if e.cmid == 1214631)
    assert report.kind == "assign"
    assert report.title == "[제출함] 최종 레포트"
    assert report.course == "학생자율연구" and report.course_id == 124239
    assert report.end == kst(2026, 12, 14, 23, 59)
    assert report.url == "https://cyber.gachon.ac.kr/mod/assign/view.php?id=1214631"

    notice = next(e for e in events if e.cmid == 1270383)
    assert notice.end == kst(2026, 12, 15)
    dumped = "".join(e.model_dump_json() for e in events)
    assert "sesskey" not in dumped and "authtoken" not in dumped


def test_merge_deadlines(load_fixture: Load) -> None:
    ical = parse_ical(load_fixture("deadlines/calendar_monthnow.ics"))
    upcoming = parse_upcoming(load_fixture("deadlines/calendar_upcoming.html"))
    merged = merge_deadlines(ical, upcoming)
    assert len(merged) == 7 + 5 - 2
    report = [m for m in merged if m.title == "[제출함] 최종 레포트"]
    assert len(report) == 1
    assert report[0].source == "ical+upcoming"
    assert report[0].cmid == 1214631 and report[0].end == kst(2026, 12, 14, 23, 59)
    # UTC 날짜 20261214로 내보내진 KST 12-15 00:00 마감도 같은 일정으로 합친다.
    notice = [m for m in merged if m.title == "기말 고사 점수 개별 공지"]
    assert len(notice) == 1 and notice[0].cmid == 1270383


# ── 퀴즈·VOD ───────────────────────────────────────────────


def test_parse_quiz_index(load_fixture: Load) -> None:
    (quiz,) = parse_quiz_index(load_fixture("deadlines/quiz_index_en.html"))
    assert quiz.week == "3주차 [9월15일 - 9월21일]"
    assert quiz.name == "Open-Book Quiz"
    assert quiz.cmid == 1219659
    assert quiz.closes == kst(2026, 9, 16, 23, 59)
    assert quiz.grade is None


def test_parse_vod_index(load_fixture: Load) -> None:
    items = parse_vod_index(load_fixture("deadlines/vod_index_en.html"))
    assert [i.cmid for i in items] == [1211501, 1219663]
    assert items[0].week == "1주차 [9월01일 - 9월07일]"
    assert items[0].name.startswith("02basics-CA26_logic_gate")
    assert items[0].description == "4-input mux부터 강의동영상입니다."
    assert items[1].description == ""


def test_merge_falls_back_to_title_when_cmid_differs(load_fixture: Load) -> None:
    # 설명문이 다른 활동을 링크해 iCal 쪽 cmid가 틀려도 제목+마감으로 합친다.
    ics = (
        "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nBEGIN:VEVENT\r\nUID:1@x\r\n"
        "SUMMARY:[제출함] 최종 레포트 \r\n"
        "DESCRIPTION:참고: https://cyber.gachon.ac.kr/mod/assign/view.php?id=999\r\n"
        "DTSTART;VALUE=DATE:20261214\r\nDTEND;VALUE=DATE:20261215\r\n"
        "END:VEVENT\r\nEND:VCALENDAR\r\n"
    )
    (item,) = parse_ical(ics)
    assert item.cmid == 999
    upcoming = parse_upcoming(load_fixture("deadlines/calendar_upcoming.html"))
    merged = merge_deadlines([item], upcoming)
    assert len(merged) == len(upcoming)
    report = [m for m in merged if norm_title(m.title) == "[제출함] 최종 레포트"]
    assert len(report) == 1 and report[0].cmid == 1214631


@pytest.mark.parametrize("label", ["채점자", "Graded by", "채점자 :"])
def test_feedback_drops_plain_text_grader(label: str) -> None:
    # 채점자 이름이 링크·사진 없이 일반 텍스트로만 나와도 피드백에 섞지 않는다.
    html = f"""<div id="region-main"><h2>과제</h2>
    <div class="feedback">
      <div class="lxp-info-items"><div>{label}</div><div>채점인물</div></div>
      <div class="lxp-info-items"><div>피드백</div><div>잘했습니다</div></div>
    </div></div>"""
    a = parse_assignment(html, now=NOW)
    assert a.grade_feedback == "잘했습니다"
    assert "채점인물" not in a.model_dump_json()


def test_submitted_file_types_dedup_lowercase() -> None:
    html = """<div id="region-main"><h2>과제1</h2>
    <div class="submissionstatustable"><div class="lxp-files-list">
    <a class="text-truncate" href="#">보고서_가.PDF</a>
    <a class="text-truncate" href="#">보고서_나.pdf</a>
    <a class="text-truncate" href="#">코드.tar.gz</a>
    <a class="text-truncate" href="#">README</a>
    </div></div></div>"""
    a = parse_assignment(html, now=NOW)
    assert (a.file_count, a.file_types) == (4, ["pdf", "gz"])
    assert "보고서" not in a.model_dump_json()
