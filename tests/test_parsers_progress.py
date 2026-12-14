from __future__ import annotations

from collections.abc import Callable

import pytest

from gachon_mcp.errors import ParseError
from gachon_mcp.parsers.progress import parse_grades, parse_progress, time_to_seconds

Load = Callable[[str], str]

# 픽스처와 과제 설명에 나오는 가짜 개인정보. 어떤 출력에도 나오면 안 된다.
FAKE_PII = ("200000000", "hong gildong", "010-0000-0000", "02-000-0000", "192.0.2.1")


def test_time_to_seconds() -> None:
    assert time_to_seconds("34:48") == 34 * 60 + 48
    assert time_to_seconds("1:02:03") == 3723
    assert time_to_seconds("0:00") == 0
    assert time_to_seconds("") is None
    assert time_to_seconds(None) is None
    assert time_to_seconds("Details") is None


def test_progress_rows(load_fixture: Load) -> None:
    progress = parse_progress(load_fixture("progress/progress_en.html"))
    assert progress.course_id == 125773
    assert [r.week for r in progress.rows] == list(range(1, 16))

    first = progress.rows[0]
    assert first.resource == "02basics-CA26_logic_gate(4-Mux부터) - 녹화강의"
    assert first.module == "vod"
    assert first.required == "34:48"
    assert first.recognized == "38:42"
    assert first.required_seconds == 2088
    assert first.recognized_seconds == 2322
    assert first.satisfied is True
    assert first.views == 2

    week4 = progress.rows[3]
    assert week4.week == 4
    assert week4.required_seconds == 26 * 60 + 17
    assert week4.recognized_seconds == 29 * 60 + 14
    assert week4.satisfied is True
    assert week4.views == 1

    # 자료가 없는 주차는 resource=None인 행으로 남긴다.
    empty = progress.rows[1]
    assert empty.resource is None
    assert empty.required is None
    assert empty.satisfied is None
    assert empty.views is None
    assert sum(r.resource is not None for r in progress.rows) == 2
    assert progress.unsatisfied_weeks == []


def test_progress_drops_personal_info(load_fixture: Load) -> None:
    progress = parse_progress(load_fixture("progress/progress_en.html"))
    dumped = progress.model_dump_json()
    for value in FAKE_PII:
        assert value not in dumped
    # 시청 기록 상세(시작·종료 시각, 내부 트래킹 값)도 담지 않는다.
    for leaked in ("1788361200", "169870", "2026-09-03", "Details"):
        assert leaked not in dumped


_ROWSPAN_HTML = """
<html lang="ko"><body class="format-ubsweeks lang-ko course-777">
<div id="region-main">
<table class="table"><tbody>
<tr><th>학번</th><td>200000000</td></tr>
<tr><th>이름</th><td>hong gildong</td></tr>
<tr><th>휴대폰</th><td>010-0000-0000</td></tr>
</tbody></table>
<table class="table user_progress">
<thead><tr><th>주차</th><th>강의 자료</th><th>출석인정 요구시간</th>
<th>학습인정시간<span class="helptooltip"></span></th></tr></thead>
<tbody>
<tr><td rowspan="2"><div class="sectiontitle">3</div></td>
<td><img src="https://cyber.gachon.ac.kr/theme/image.php/coursemosv2/vod/1/icon"> 첫 영상</td>
<td>10:00</td>
<td>12:00<br><button class="track_detail" data-modname="vod">상세보기 (3)</button></td></tr>
<tr><td><img src="https://cyber.gachon.ac.kr/theme/image.php/coursemosv2/vod/1/icon"> 둘째 영상</td>
<td>1:05:00</td>
<td>40:00<br><button class="track_detail" data-modname="vod">상세보기 (1)</button></td></tr>
<tr><td><div class="sectiontitle">4</div></td>
<td>셋째 영상</td><td>20:00</td><td>&nbsp;</td></tr>
</tbody></table>
<table class="progress_detail"><tbody><tr><td>192.0.2.1 (PC)</td></tr></tbody></table>
</div></body></html>
"""


def test_progress_rowspan_and_unsatisfied() -> None:
    progress = parse_progress(_ROWSPAN_HTML)
    assert progress.course_id == 777
    rows = progress.rows
    assert [(r.week, r.resource) for r in rows] == [
        (3, "첫 영상"),
        (3, "둘째 영상"),
        (4, "셋째 영상"),
    ]
    assert rows[0].satisfied is True
    assert rows[0].views == 3
    assert rows[1].required_seconds == 3900
    assert rows[1].recognized_seconds == 2400
    assert rows[1].satisfied is False
    assert rows[1].views == 1
    # 아직 시청하지 않은 자료는 인정 시간이 없고 미충족이다.
    assert rows[2].recognized is None
    assert rows[2].satisfied is False
    assert rows[2].views is None
    assert progress.unsatisfied_weeks == [3, 4]

    dumped = progress.model_dump_json()
    for value in FAKE_PII:
        assert value not in dumped


def test_progress_missing_table() -> None:
    with pytest.raises(ParseError):
        parse_progress("<html><body><table><tr><td>x</td></tr></table></body></html>")


def test_grades_items(load_fixture: Load) -> None:
    grades = parse_grades(load_fixture("progress/grades_en.html"))
    assert grades.course_id == 125773
    items = grades.items
    assert [i.name for i in items] == [
        "컴퓨터구조",
        "HW1",
        "HW2",
        "final exam score",
        "Course total",
    ]

    category = items[0]
    assert category.is_category is True
    assert category.grade is None
    assert category.range is None

    hw1 = items[1]
    assert hw1.is_category is False
    assert hw1.weight is None  # "-"
    assert hw1.grade is None  # "-"
    assert hw1.range == "0–100"
    assert hw1.percentage is None
    assert hw1.feedback is None  # &nbsp;
    assert hw1.contribution is None

    final = items[3]
    assert final.grade == "70.00"
    assert final.percentage == "70.00 %"

    total = items[4]
    assert total.is_category is False
    assert "Simple weighted mean" not in total.name

    dumped = grades.model_dump_json()
    for value in FAKE_PII:
        assert value not in dumped


_KO_GRADES_HTML = """
<html lang="ko"><body class="lang-ko course-55">
<h2>사용자 보고서 - hong gildong</h2>
<table class="generaltable user-grade">
<thead><tr><th colspan="2">평가 항목</th><th>계산된 가중치</th><th>성적</th><th>범위</th>
<th>백분율</th><th>피드백</th><th>강좌 총점 기여도</th></tr></thead>
<tbody>
<tr><td rowspan="2"></td><th colspan="7">중간고사 묶음</th></tr>
<tr><th>중간고사</th><td>40.00 %</td><td>35.00</td><td>0–50</td><td>70.00 %</td>
<td>잘했습니다</td><td>28.00 %</td></tr>
</tbody></table></body></html>
"""


def test_grades_korean_headers_without_column_classes() -> None:
    grades = parse_grades(_KO_GRADES_HTML)
    assert grades.course_id == 55
    category, midterm = grades.items
    assert category.name == "중간고사 묶음"
    assert category.is_category is True
    assert midterm.name == "중간고사"
    assert midterm.is_category is False
    assert midterm.weight == "40.00 %"
    assert midterm.grade == "35.00"
    assert midterm.range == "0–50"
    assert midterm.percentage == "70.00 %"
    assert midterm.feedback == "잘했습니다"
    assert midterm.contribution == "28.00 %"
    assert "hong gildong" not in grades.model_dump_json()


def test_grades_missing_table() -> None:
    with pytest.raises(ParseError):
        parse_grades("<html><body><p>없음</p></body></html>")


def test_grades_refuses_grader_view() -> None:
    table = '<table class="user-grade"><tbody><tr><th>HW</th><td>1</td></tr></tbody></table>'
    with pytest.raises(ParseError) as exc:
        parse_grades(f"<html><body>{table}{table}</body></html>")
    assert "다른 학생" in exc.value.user_message
    selector = '<select name="userid"><option value="1">A</option></select>'
    with pytest.raises(ParseError):
        parse_grades(f"<html><body>{selector}{table}</body></html>")


def test_progress_refuses_multiple_users() -> None:
    table = (
        '<table class="user_progress"><thead><tr><th>Week</th><th>Resources</th></tr></thead>'
        '<tbody><tr><td><div class="sectiontitle">1</div></td><td>x</td></tr></tbody></table>'
    )
    with pytest.raises(ParseError) as exc:
        parse_progress(f"<html><body>{table}{table}</body></html>")
    assert "다른 학생" in exc.value.user_message
