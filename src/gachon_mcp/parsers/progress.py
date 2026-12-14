"""학습 진도·성적 파서 (담당: progress 워커).

담당 페이지:
- `/report/ubcompletion/progress.php?id={courseId}` 학습 진도(VOD 출석).
  맨 위 개인정보 표(학번, 이름, 휴대폰)와 IP 열은 반드시 버린다.
- `/grade/report/user/index.php?id={courseId}` 본인 성적

개인정보 원칙(AGENTS.md §3-5):
- 진도 페이지는 `table.user_progress`만 읽는다. 맨 위 개인정보 표, 제목(`h2`의 이름),
  `progress_detail` 표(시청 시각, IP, 기기, 내부 트래킹 값)는 아예 선택하지 않는다.
- 성적 페이지는 `table.user-grade`만 읽는다. 제목(`h2`의 이름)은 읽지 않는다.

언어(한국어/영어 강좌)에 기대지 않도록 클래스와 구조로 먼저 판정하고,
라벨은 구조로 알 수 없을 때만 `match_label`로 쓴다.
"""

from __future__ import annotations

import re

from pydantic import BaseModel
from selectolax.lexbor import LexborHTMLParser, LexborNode

from gachon_mcp.errors import ParseError
from gachon_mcp.parsers._base import match_label, parse, text

_GRADER_VIEW_MESSAGE = (
    "다른 학생의 정보가 함께 보이는 화면(조교·교수 권한)이라 읽지 않습니다. "
    "본인 학생 화면에서만 지원합니다."
)

# ── 모델 ──────────────────────────────────────────────────


class ProgressRow(BaseModel):
    """학습 진도 표의 한 행(주차의 학습자료 하나).

    자료가 없는 주차도 `resource=None`인 행으로 남긴다(주차 목록이 빠짐없이 보이도록).
    한 주차에 자료가 여러 개면 같은 `week`로 여러 행이 나온다.
    """

    week: int
    resource: str | None
    """학습자료(주로 VOD) 이름. 자료가 없는 주차면 None."""
    module: str | None
    """활동 종류(예: 'vod'). 알 수 없으면 None."""
    required: str | None
    """출석 인정 요구 시간(예: '34:48')."""
    recognized: str | None
    """인정된 학습 시간(예: '38:42')."""
    required_seconds: int | None
    recognized_seconds: int | None
    satisfied: bool | None
    """인정 시간 ≥ 요구 시간이면 True. 요구 시간이 없으면 None.
    요구 시간은 있는데 인정 시간이 비어 있으면(아직 시청하지 않음) False."""
    views: int | None
    """시청 기록 수('Details (2)'의 2)."""


class Progress(BaseModel):
    """한 강좌의 주차별 VOD 출석 인정 현황."""

    course_id: int | None
    rows: list[ProgressRow]
    unsatisfied_weeks: list[int]
    """요구 시간을 채우지 못한 자료가 있는 주차(중복 없이 오름차순)."""


class GradeItem(BaseModel):
    """성적 표의 한 행. 값이 '-'이거나 비어 있으면 None."""

    name: str
    weight: str | None
    grade: str | None
    range: str | None
    percentage: str | None
    feedback: str | None
    contribution: str | None
    """강좌 총점 기여도."""
    is_category: bool
    """성적 카테고리 제목 행이면 True(값 열이 없다)."""


class Grades(BaseModel):
    course_id: int | None
    items: list[GradeItem]


# ── 공용 ──────────────────────────────────────────────────

_COURSE_CLASS_RE = re.compile(r"(?:^|\s)course-(\d+)(?:\s|$)")
_TIME_RE = re.compile(r"\d+(?::\d{1,2}){1,2}")
_INT_RE = re.compile(r"\d+")


def _course_id(tree: LexborHTMLParser) -> int | None:
    body = tree.css_first("body")
    if body is None:
        return None
    m = _COURSE_CLASS_RE.search(body.attributes.get("class") or "")
    return int(m.group(1)) if m else None


def _value(s: str) -> str | None:
    s = s.strip()
    return None if s in ("", "-") else s


def time_to_seconds(s: str | None) -> int | None:
    """'34:48'(분:초) 또는 '1:02:03'(시:분:초)을 초로 바꾼다. 형식이 다르면 None."""
    if not s or not re.fullmatch(r"\d+(?::\d{1,2}){1,2}", s.strip()):
        return None
    total = 0
    for part in s.strip().split(":"):
        total = total * 60 + int(part)
    return total


# ── 학습 진도 ─────────────────────────────────────────────

_PROGRESS_LABELS: dict[str, list[str]] = {
    "week": ["Week", "주차", "주"],
    "resource": ["Resources", "Resource", "학습자료", "강의자료", "자료"],
    "required": [
        "출석인정 요구시간",
        "출석인정요구시간",
        "Required time for attendance",
        "Attendance required time",
        "Required time",
    ],
    "recognized": ["Recognition Time", "인정시간", "학습인정시간", "출석인정시간"],
}
_DEFAULT_PROGRESS_COLUMNS: dict[int, list[str]] = {
    4: ["week", "resource", "required", "recognized"],
    3: ["week", "resource", "recognized"],
}


def _progress_columns(table: LexborNode) -> list[str | None]:
    headers = table.css("thead tr th")
    keys: list[str | None] = []
    for th in headers:
        if th.css_first(".helptooltip") is not None:
            # 도움말 아이콘이 붙은 열은 인정 시간이다(라벨 언어와 무관).
            keys.append("recognized")
            continue
        keys.append(match_label(text(th), _PROGRESS_LABELS))
    default = _DEFAULT_PROGRESS_COLUMNS.get(len(keys))
    if default is not None:
        keys = [k if k is not None else default[i] for i, k in enumerate(keys)]
    if "resource" not in keys:
        raise ParseError()
    return keys


def _week_number(cell: LexborNode) -> int | None:
    title = cell.css_first(".sectiontitle")
    if title is None:
        return None
    m = _INT_RE.search(text(title))
    if m is None:
        m = _INT_RE.search(title.attributes.get("data-original-title") or "")
    return int(m.group()) if m else None


def _module(cell: LexborNode) -> str | None:
    button = cell.css_first("button.track_detail")
    if button is not None and button.attributes.get("data-modname"):
        return button.attributes.get("data-modname")
    img = cell.css_first("img")
    if img is not None:
        m = re.search(r"/coursemosv2/([a-z_]+)/\d+/icon", img.attributes.get("src") or "")
        if m:
            return m.group(1)
    return None


def parse_progress(html: str) -> Progress:
    """`/report/ubcompletion/progress.php` → 주차별 VOD 출석 인정 현황.

    `table.user_progress`만 읽는다. 개인정보 표와 시청 기록 상세 표는 건드리지 않는다.
    주차 셀은 rowspan으로 여러 행을 덮을 수 있어, 주차 셀(`.sectiontitle`)이 없는 행은
    바로 앞 주차에 속한 것으로 본다.
    """
    tree = parse(html)
    tables = tree.css("table.user_progress")
    if not tables:
        raise ParseError()
    if len(tables) > 1:
        # 여러 사용자의 진도가 함께 나오는 화면. 본인 것인지 구조로 가릴 수 없어 읽지 않는다.
        raise ParseError(_GRADER_VIEW_MESSAGE)
    table = tables[0]
    columns = _progress_columns(table)

    rows: list[ProgressRow] = []
    current_week: int | None = None
    for tr in table.css("tbody tr"):
        cells = [c for c in tr.iter() if c.tag in ("td", "th")]
        if not cells:
            continue
        week = _week_number(cells[0])
        if week is not None:
            current_week = week
            row_keys = columns
        else:
            # rowspan으로 주차 셀이 빠진 행.
            row_keys = [k for k in columns if k != "week"]
        if current_week is None:
            continue
        values: dict[str, LexborNode] = {}
        for key, cell in zip(row_keys, cells, strict=False):
            if key is not None:
                values[key] = cell

        resource_cell = values.get("resource")
        resource = _value(text(resource_cell)) if resource_cell is not None else None
        required = _first_time(values.get("required"))
        recognized_cell = values.get("recognized")
        recognized = _first_time(recognized_cell)
        required_s = time_to_seconds(required)
        recognized_s = time_to_seconds(recognized)
        if required_s is None or resource is None:
            satisfied = None
        else:
            satisfied = (recognized_s or 0) >= required_s
        module = None
        if resource_cell is not None and resource is not None:
            module = _module(recognized_cell) if recognized_cell is not None else None
            module = module or _module(resource_cell)
        rows.append(
            ProgressRow(
                week=current_week,
                resource=resource,
                module=module,
                required=required,
                recognized=recognized,
                required_seconds=required_s,
                recognized_seconds=recognized_s,
                satisfied=satisfied,
                views=_views(recognized_cell),
            )
        )
    unsatisfied = sorted({r.week for r in rows if r.satisfied is False})
    return Progress(course_id=_course_id(tree), rows=rows, unsatisfied_weeks=unsatisfied)


def _first_time(cell: LexborNode | None) -> str | None:
    if cell is None:
        return None
    m = _TIME_RE.search(text(cell))
    return m.group() if m else None


def _views(cell: LexborNode | None) -> int | None:
    if cell is None:
        return None
    button = cell.css_first("button.track_detail") or cell.css_first("button")
    if button is None:
        return None
    m = re.search(r"\((\d+)\)", text(button))
    return int(m.group(1)) if m else None


# ── 성적 ──────────────────────────────────────────────────

_GRADE_KEYS = (
    "itemname",
    "weight",
    "grade",
    "range",
    "percentage",
    "feedback",
    "contributiontocoursetotal",
)
_GRADE_LABELS: dict[str, list[str]] = {
    "itemname": ["Grade item", "평가 항목", "성적 항목", "항목"],
    "weight": ["Calculated weight", "계산된 가중치", "가중치"],
    "grade": ["Grade", "성적", "점수"],
    "range": ["Range", "범위"],
    "percentage": ["Percentage", "백분율", "비율"],
    "feedback": ["Feedback", "피드백"],
    "contributiontocoursetotal": [
        "Contribution to course total",
        "강좌 총점 기여도",
        "총점 기여도",
        "총점에 대한 기여도",
    ],
}


def _grade_key(cell: LexborNode) -> str | None:
    """셀의 `column-<키>` 클래스로 열을 판정한다. 없으면 `headers` 속성의 마지막 열 id."""
    for cls in (cell.attributes.get("class") or "").split():
        if cls.startswith("column-") and cls[len("column-") :] in _GRADE_KEYS:
            return cls[len("column-") :]
    for token in reversed((cell.attributes.get("headers") or "").split()):
        if token in _GRADE_KEYS:
            return token
    return None


def _header_keys(table: LexborNode) -> list[str | None]:
    keys: list[str | None] = []
    for th in table.css("thead tr th"):
        key = th.attributes.get("id")
        if key not in _GRADE_KEYS:
            key = match_label(text(th), _GRADE_LABELS)
        keys.append(key)
    return keys


def _item_name(cell: LexborNode) -> str:
    for hidden in cell.css(".gradeitemdescription, .gradeitemdescriptionfiller"):
        hidden.decompose()
    return text(cell)


def parse_grades(html: str) -> Grades:
    """`/grade/report/user/index.php` → 본인 성적 항목 목록."""
    tree = parse(html)
    tables = tree.css("table.user-grade")
    if not tables:
        raise ParseError()
    if len(tables) > 1 or tree.css_first("select[name=userid]") is not None:
        # 채점자 권한의 사용자 선택 화면(다른 학생 성적). 읽지 않는다(AGENTS.md §3-5).
        raise ParseError(_GRADER_VIEW_MESSAGE)
    table = tables[0]
    header_keys = _header_keys(table)
    # 헤더의 평가 항목 열은 colspan=2(들여쓰기 칸 + 이름)라서 본문 열 순서와 어긋난다.
    value_keys = [k for k in header_keys if k not in (None, "itemname")]

    items: list[GradeItem] = []
    for tr in table.css("tbody tr"):
        name_cell = tr.css_first(".column-itemname")
        if name_cell is None:
            name_cell = tr.css_first("th")
        if name_cell is None:
            continue
        # 값 셀은 이름 셀 뒤의 td다(앞의 들여쓰기 칸 `column-leader`는 제외된다).
        value_cells: list[LexborNode] = []
        seen_name = False
        for c in tr.iter():
            if c.mem_id == name_cell.mem_id:
                seen_name = True
            elif seen_name and c.tag == "td":
                value_cells.append(c)
        name = _item_name(name_cell)
        if not name:
            continue
        values: dict[str, str | None] = {}
        for i, cell in enumerate(value_cells):
            key = _grade_key(cell)
            if key is None and i < len(value_keys):
                key = value_keys[i]
            if key is not None and key != "itemname":
                values[key] = _value(text(cell))
        is_category = not value_cells and (
            "category" in (name_cell.attributes.get("class") or "")
            or (name_cell.attributes.get("id") or "").startswith("cat_")
            or name_cell.attributes.get("colspan") not in (None, "1")
        )
        items.append(
            GradeItem(
                name=name,
                weight=values.get("weight"),
                grade=values.get("grade"),
                range=values.get("range"),
                percentage=values.get("percentage"),
                feedback=values.get("feedback"),
                contribution=values.get("contributiontocoursetotal"),
                is_category=is_category,
            )
        )
    return Grades(course_id=_course_id(tree), items=items)
