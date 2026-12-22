"""강좌 파서 (담당: courses 워커).

담당 페이지:
- `/` 홈(대시보드) 강좌 목록
- `/course/view.php?id={courseId}` 주차별 구성(섹션, 텍스트 공지, 활동)

언어(한국어/영어 강좌)에 기대지 않도록 클래스와 구조로 먼저 판정한다.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel
from selectolax.lexbor import LexborNode

from gachon_mcp.errors import ParseError
from gachon_mcp.parsers._base import abs_url, parse, parse_dt, query_int, text

# ── 모델 ──────────────────────────────────────────────────


class Course(BaseModel):
    """홈 화면의 강좌 카드 하나."""

    course_id: int
    category: str
    """교과 과정, 비교과 과정, 온라인 수료과정 등 학교가 붙인 분류 라벨."""
    curricular: bool
    """정규 교과 과정이면 True. 비교과·온라인 수료과정은 False."""
    semester: str | None
    """예: '2026-2'. 비교과처럼 학기 라벨이 없으면 None."""
    title: str
    course_code: str | None
    """학수번호. 제목 끝의 '(학수번호_분반)'에서 뗀다."""
    section: str | None
    """분반."""
    professors: list[str]
    has_new: bool
    """새 글·자료가 있다는 NEW 배지."""
    url: str


BoardKind = Literal["notice", "qna", "general"]


class Activity(BaseModel):
    """주차 안의 활동(자료, 과제, 게시판, 텍스트 공지 등) 하나."""

    cmid: int
    type: str
    """ubboard, ubfile, assign, vod, quiz, zoom, url, label, folder, feedback 등."""
    name: str
    url: str | None
    info: str | None
    """제목 옆 표시 정보: 기간, 파일 크기, 영상 길이."""
    description: str | None
    """활동 아래 설명문."""
    start: datetime | None
    end: datetime | None
    late_until: datetime | None
    """VOD 지각 인정 기한."""
    text: str | None
    """label 활동(텍스트 공지)의 본문."""
    truncated: bool = False
    """text나 description을 길이 제한으로 잘랐으면 True."""
    board_kind: BoardKind | None = None
    """ubboard 활동의 게시판 종류. notice(과목공지), qna(질의응답), general(일반 게시판).
    다른 활동은 None이다."""


class Section(BaseModel):
    """주차(섹션) 하나. 0번은 강좌 개요다."""

    number: int
    title: str
    start: date | None
    end: date | None
    is_current: bool
    notice_text: str
    """섹션 요약란의 텍스트(주차별 텍스트 공지). 없으면 빈 문자열."""
    activities: list[Activity]


class CourseOutline(BaseModel):
    course_id: int | None
    format: str | None
    """강좌 형식. 예: 'ubsweeks'(주차 형식)."""
    sections: list[Section]


# ── 공용 도우미 ────────────────────────────────────────────

_WS_RE = re.compile(r"[ \t\r\f\v ]+")
_BLOCK_TAGS = frozenset(
    {
        "p",
        "div",
        "br",
        "li",
        "ul",
        "ol",
        "tr",
        "table",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "blockquote",
        "pre",
        "hr",
    }
)


def _collect(node: LexborNode, out: list[str]) -> None:
    for child in node.iter(include_text=True):
        tag = child.tag
        if tag == "-text":
            out.append(child.text_content or "")
            continue
        if tag in ("script", "style"):
            continue
        block = tag in _BLOCK_TAGS
        if block:
            out.append("\n")
        _collect(child, out)
        if block:
            out.append("\n")


def block_text(node: LexborNode | None) -> str:
    """블록 요소(p, br, div…)마다 줄을 바꾼 텍스트. 빈 줄과 중복 공백은 지운다."""
    if node is None:
        return ""
    parts: list[str] = []
    _collect(node, parts)
    lines = (_WS_RE.sub(" ", line).strip() for line in "".join(parts).split("\n"))
    return "\n".join(line for line in lines if line)


def _classes(node: LexborNode) -> list[str]:
    return (node.attributes.get("class") or "").split()


# ── 강좌 목록 ──────────────────────────────────────────────

_CODE_RE = re.compile(r"\s*\(\s*([0-9A-Za-z]+)_([0-9A-Za-z]+)\s*\)\s*$")


def parse_courses(html: str) -> list[Course]:
    """홈(`/`)의 '나의 강좌' 카드 목록을 파싱한다."""
    tree = parse(html)
    ul = tree.css_first("#region-main ul.my-course-lists") or tree.css_first("ul.my-course-lists")
    if ul is None:
        # 수강 강좌가 없으면 목록(ul)이 없을 수 있다. 본문 영역까지 없으면 구조가 바뀐 것이다.
        if tree.css_first("#region-main") is None:
            raise ParseError()
        return []
    courses: list[Course] = []
    for li in ul.css("li"):
        link = li.css_first("a.course_link")
        if link is None:
            continue
        href = link.attributes.get("href") or ""
        course_id = query_int(href, "id")
        if course_id is None:
            continue

        category = ""
        semester: str | None = None
        for label in li.css(".label-course"):
            value = text(label)
            if "label-course-semester" in _classes(label):
                semester = value or None
            elif not category:
                category = value

        h3 = li.css_first("h3")
        has_new = h3 is not None and h3.css_first("span.new") is not None
        title = text(h3)
        if h3 is not None:
            for badge in h3.css("span.new"):
                badge_text = text(badge)
                if badge_text and title.endswith(badge_text):
                    title = title[: -len(badge_text)].rstrip()
        course_code: str | None = None
        section: str | None = None
        m = _CODE_RE.search(title)
        if m:
            course_code, section = m.group(1), m.group(2)
            title = title[: m.start()].rstrip()

        prof = text(li.css_first(".prof"))
        professors = [p.strip() for p in prof.split("/") if p.strip()]

        li_classes = _classes(li)
        if any(c.startswith("course_label_") for c in li_classes):
            curricular = "course_label_re" in li_classes
        else:
            curricular = semester is not None

        courses.append(
            Course(
                course_id=course_id,
                category=category,
                curricular=curricular,
                semester=semester,
                title=title,
                course_code=course_code,
                section=section,
                professors=professors,
                has_new=has_new,
                url=abs_url(href),
            )
        )
    return courses


# ── 강좌 주차 구성 ─────────────────────────────────────────

_KO_MD_RE = re.compile(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일")
_MONTHS = {
    "jan": 1,
    "feb": 2,
    "mar": 3,
    "apr": 4,
    "may": 5,
    "jun": 6,
    "jul": 7,
    "aug": 8,
    "sep": 9,
    "oct": 10,
    "nov": 11,
    "dec": 12,
}
_MONTH_NAME = r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?"
_EN_MD_RE = re.compile(rf"\b{_MONTH_NAME}\s+(\d{{1,2}})\b", re.IGNORECASE)
_EN_DM_RE = re.compile(rf"\b(\d{{1,2}})\s+{_MONTH_NAME}", re.IGNORECASE)
_DT = r"\d{4}-\d{2}-\d{2}\s+\d{1,2}:\d{2}(?::\d{2})?"
_RANGE_RE = re.compile(rf"({_DT})\s*~\s*({_DT})")
_DT_RE = re.compile(_DT)
_LABEL_NAME_LEN = 50


def _month_days(title: str) -> list[tuple[int, int]]:
    """섹션 제목에서 (월, 일) 쌍을 나온 순서대로 뽑는다. 한국어 형식을 먼저 본다."""
    pairs = [(int(m), int(d)) for m, d in _KO_MD_RE.findall(title)]
    if len(pairs) >= 2:
        return pairs
    found: list[tuple[int, int, int]] = []
    for m in _EN_MD_RE.finditer(title):
        found.append((m.start(), _MONTHS[m.group(1).lower()[:3]], int(m.group(2))))
    if len(found) < 2:
        found = [
            (m.start(), _MONTHS[m.group(2).lower()[:3]], int(m.group(1)))
            for m in _EN_DM_RE.finditer(title)
        ]
    found.sort()
    return [(mo, d) for _, mo, d in found]


def _safe_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _section_dates(title: str, year: int) -> tuple[date | None, date | None]:
    pairs = _month_days(title)
    if len(pairs) < 2:
        return None, None
    (sm, sd), (em, ed) = pairs[0], pairs[1]
    start = _safe_date(year, sm, sd)
    end = _safe_date(year + 1 if em < sm else year, em, ed)
    if start is None or end is None:
        return None, None
    return start, end


def _guess_year(month: int, today: date) -> int:
    """연도 없는 첫 주차의 월로 학기 연도를 추정한다.

    지난 학기를 다시 보는 일이 많으므로 과거 쪽으로 기운다. 첫 주차 월이 이번 달보다
    한 달 넘게 뒤면(예: 5월에 9월 시작 강좌) 작년 학기로 본다.
    """
    return today.year - 1 if month > today.month + 1 else today.year


_BOARD_ICON_RE = re.compile(r"/mod_icon/(ubboard(?:_[a-z]+)?)(?:[/?#]|$)")


def _board_kind(li: LexborNode) -> BoardKind:
    """ubboard 활동 아이콘 이름으로 게시판 종류를 정한다.

    `.../course_format/mod_icon/ubboard_notice`는 과목공지, `..._qna`는 질의응답이다.
    `mod_icon/ubboard`나 테마 기본 아이콘(`theme/image.php/.../ubboard/.../icon`) 등
    나머지는 모두 일반 게시판(학생이 글을 쓸 수 있는 게시판)으로 본다.
    """
    icon = li.css_first(".activityinstance img.activityicon") or li.css_first("img.activityicon")
    src = (icon.attributes.get("src") or "") if icon is not None else ""
    m = _BOARD_ICON_RE.search(src)
    name = m.group(1) if m else ""
    if name == "ubboard_notice":
        return "notice"
    if name == "ubboard_qna":
        return "qna"
    return "general"


def _activity(li: LexborNode) -> Activity | None:
    cmid = None
    m = re.fullmatch(r"module-(\d+)", li.id or "")
    if m:
        cmid = int(m.group(1))
    if cmid is None:
        return None
    mod_type = "unknown"
    for cls in _classes(li):
        if cls.startswith("modtype_"):
            mod_type = cls[len("modtype_") :]
            break

    # 설명문 안에 다른 활동 블록이 중첩될 수 있으므로(zoom), 바깥 블록만 본다.
    instance = li.css_first(".activityinstance")
    link = None
    name = ""
    info_node = None
    if instance is not None:
        link = instance.css_first("a[href]")
        name_node = instance.css_first(".instancename")
        if name_node is not None:
            name = text(name_node)
            hidden = text(name_node.css_first(".accesshide"))
            if hidden and name.endswith(hidden):
                name = name[: -len(hidden)].rstrip()
            elif not hidden:
                # 유형 텍스트가 span 없이 이름 끝에 붙은 경우(zoom, url): 아이콘 alt와 같으면 뗀다.
                icon = instance.css_first("img.activityicon")
                alt = ((icon.attributes.get("alt") or "") if icon is not None else "").strip()
                if alt and name.endswith(alt) and len(name) > len(alt):
                    name = name[: -len(alt)].rstrip()
        info_node = instance.css_first(".displayoptions")

    url = None
    if link is not None and name:
        href = link.attributes.get("href")
        url = abs_url(href) if href else None

    info = text(info_node) or None
    if info:
        info = info.lstrip(", ").strip() or None
    description = block_text(li.css_first(".contentafterlink")) or None

    body = None
    if mod_type == "label" or (not name and li.css_first(".contentwithoutlink") is not None):
        body = block_text(li.css_first(".contentwithoutlink")) or None
        if not name and body:
            first = body.split("\n", 1)[0]
            name = first[:_LABEL_NAME_LEN] + ("…" if len(first) > _LABEL_NAME_LEN else "")

    start = end = late_until = None
    if info:
        rng = _RANGE_RE.search(info)
        if rng:
            start, end = parse_dt(rng.group(1)), parse_dt(rng.group(2))
        late_node = info_node.css_first(".text-late") if info_node is not None else None
        late_m = _DT_RE.search(text(late_node)) if late_node is not None else None
        if late_m is None:
            # .text-late가 없으면 기간 뒤 괄호 안의 날짜를 지각 기한으로 본다.
            late_m = re.search(rf"~\s*{_DT}\s*\([^()]*?({_DT})\s*\)", info)
            late_value = late_m.group(1) if late_m else None
        else:
            late_value = late_m.group(0)
        if late_value:
            late_until = parse_dt(late_value)

    return Activity(
        cmid=cmid,
        type=mod_type,
        name=name,
        url=url,
        info=info,
        description=description,
        start=start,
        end=end,
        late_until=late_until,
        text=body,
        board_kind=_board_kind(li) if mod_type == "ubboard" else None,
    )


def parse_course_outline(
    html: str, *, year: int | None = None, today: date | None = None
) -> CourseOutline:
    """강좌 페이지(`/course/view.php?id=`)의 주차별 구성을 파싱한다.

    `year`는 학기 연도(첫 학기 날짜의 연도)다. 없으면 `today`(기본: 오늘)로 추정한다.
    """
    tree = parse(html)
    body = tree.body
    course_id = None
    fmt = None
    if body is not None:
        for cls in _classes(body):
            if cls.startswith("format-") and fmt is None:
                fmt = cls[len("format-") :]
            elif cls.startswith("course-") and course_id is None and cls[7:].isdigit():
                course_id = int(cls[7:])

    root = tree.css_first("#region-main") or body
    if root is None:
        raise ParseError()

    nodes: dict[int, LexborNode] = {}
    seen_count: dict[int, int] = {}
    current: set[int] = set()
    for li in root.css("li.section[id^=section-]"):
        m = re.fullmatch(r"section-(\d+)", li.id or "")
        if not m:
            continue
        number = int(m.group(1))
        seen_count[number] = seen_count.get(number, 0) + 1
        if "current" in _classes(li):
            current.add(number)
        nodes.setdefault(number, li)
    if not nodes:
        raise ParseError()

    titles = {number: text(nodes[number].css_first(".sectionname")) for number in sorted(nodes)}
    if year is None:
        # 모든 섹션에 같은 기준 연도를 쓴다. 섹션마다 따로 추정하면 한 학기가 두 해로 갈린다.
        today = today or date.today()
        first = next((pairs[0] for t in titles.values() if (pairs := _month_days(t))), None)
        year = _guess_year(first[0], today) if first else today.year

    sections: list[Section] = []
    sec_year = year
    for number, title in titles.items():
        li = nodes[number]
        start, end = _section_dates(title, sec_year)
        # 학기가 해를 넘기면(예: 겨울 계절학기) 앞 섹션보다 한참 이르게 나온다.
        if start is not None and sections:
            prev = next((s.start for s in reversed(sections) if s.start), None)
            if prev is not None and (prev - start).days > 180:
                sec_year += 1
                start, end = _section_dates(title, sec_year)

        content = li.css_first(".content")
        summary = (content or li).css_first(".summary")
        activities = [
            act for act in (_activity(a) for a in li.css("li.activity")) if act is not None
        ]
        sections.append(
            Section(
                number=number,
                title=title,
                start=start,
                end=end,
                is_current=number in current or seen_count[number] > 1,
                notice_text=block_text(summary),
                activities=activities,
            )
        )
    return CourseOutline(course_id=course_id, format=fmt, sections=sections)
