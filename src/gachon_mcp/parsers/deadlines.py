"""마감 파서 (담당: deadlines 워커).

담당 페이지:
- iCal 내보내기 (`/calendar/export_execute.php`, `http.fetch_ical`로 받음)
- `/calendar/view.php?view=upcoming` 예정된 일정
- `/mod/assign/view.php?id={cmid}` 과제(설명, 제출 여부, 남은 기한)
- `/mod/quiz/index.php?id={courseId}` 퀴즈 목록
- `/mod/vod/index.php?id={courseId}` VOD 목록

판정은 클래스와 구조로 먼저 하고, 라벨이 꼭 필요할 때만 한·영 사전을 쓴다(언어 무관).
다른 학생 정보, 채점자 이름, 내 제출물 본문, 제출 파일 링크는 담지 않는다.
"""

from __future__ import annotations

import re
from datetime import date, datetime, time, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from icalendar import Calendar
from pydantic import BaseModel
from selectolax.lexbor import LexborNode

from gachon_mcp.config import TZ
from gachon_mcp.parsers._base import abs_url, match_label, parse, parse_dt, query_int, text

Kind = Literal["assign", "quiz", "vod", "course_event", "unknown"]
Timing = Literal["early", "overdue", "late", "on_time", "open"]

_UTC = ZoneInfo("UTC")
_KNOWN_MODS: dict[str, Kind] = {"assign": "assign", "quiz": "quiz", "vod": "vod"}
_MOD_URL_RE = re.compile(r"/mod/([a-z0-9_]+)/view\.php\?(?:[^\s\"'<>]*&)?id=(\d+)")
_QUIZ_SUMMARY_RE = re.compile(r"\((?:quiz (?:opens|closes)|퀴즈 (?:시작|종료))\)", re.I)
_WS_RE = re.compile(r"\s+")
_GRADE_RE = re.compile(r"(-?[\d.]+)\s*/\s*(-?[\d.]+)")
_ICAL_ESCAPE_RE = re.compile(r"\\([\\,;:nN])")


# ── 모델 ────────────────────────────────────────────────────


class Deadline(BaseModel):
    """마감이나 일정 한 건.

    `date_only`가 True면 iCal에 날짜만 있는 항목이다. 사이버캠퍼스(Moodle 2.9)는 시각 없는
    마감을 UTC 날짜로 내보내므로, 실제 마감 시각은 `start`~`end`(KST 09:00~다음 날 09:00)
    사이 어딘가다. 정렬과 기간 필터는 `end`(가장 늦은 가능 시각)로 한다.
    """

    uid: str
    title: str
    course: str | None = None
    course_id: int | None = None
    start: datetime
    end: datetime
    date_only: bool = False
    kind: Kind = "unknown"
    cmid: int | None = None
    url: str | None = None
    source: Literal["ical", "upcoming", "ical+upcoming"]


class GraderSummary(BaseModel):
    """채점자(조교·교수) 화면의 요약 수치. 학생 개인 정보는 담지 않는다."""

    participants: int | None = None
    submitted: int | None = None
    needs_grading: int | None = None


class Assignment(BaseModel):
    cmid: int | None = None
    course_id: int | None = None
    title: str
    intro: str
    intro_files: list[str] = []
    role: Literal["student", "grader"]
    submitted: bool | None = None
    graded: bool | None = None
    timing: Timing | None = None
    due: datetime | None = None
    time_remaining_text: str | None = None
    last_modified: datetime | None = None
    attempt_text: str | None = None
    group: str | None = None
    file_count: int = 0
    """내 제출 파일 수. 파일명은 학번·이름을 담는 경우가 많아 돌려주지 않는다."""
    file_types: list[str] = []
    """내 제출 파일의 소문자 확장자(중복 제거, 처음 나온 순서). 예: ["pdf", "zip"]."""
    grade: str | None = None
    grade_feedback: str | None = None
    grader_summary: GraderSummary | None = None


class QuizItem(BaseModel):
    week: str
    name: str
    cmid: int | None
    closes: datetime | None
    grade: str | None


class VodItem(BaseModel):
    week: str
    name: str
    cmid: int | None
    description: str


# ── 공용 ────────────────────────────────────────────────────


def _children(node: LexborNode) -> list[LexborNode]:
    """요소 자식만(텍스트 노드 제외)."""
    return [c for c in node.iter() if c.tag and not c.tag.startswith("-")]


def _pairs(scope: LexborNode | None) -> list[tuple[str, LexborNode]]:
    """`.lxp-info-items`의 (라벨 텍스트, 값 노드) 쌍."""
    if scope is None:
        return []
    out: list[tuple[str, LexborNode]] = []
    for item in scope.css(".lxp-info-items"):
        kids = _children(item)
        if len(kids) >= 2:
            out.append((text(kids[0]), kids[1]))
    return out


def _body_int(html_body: LexborNode | None, prefix: str) -> int | None:
    if html_body is None:
        return None
    for cls in (html_body.attributes.get("class") or "").split():
        if cls.startswith(prefix):
            rest = cls[len(prefix) :]
            if rest.isdigit():
                return int(rest)
    return None


def _kind_from_url(url: str | None) -> tuple[Kind, int | None]:
    if not url:
        return "unknown", None
    m = _MOD_URL_RE.search(url)
    if m:
        return _KNOWN_MODS.get(m.group(1), "unknown"), int(m.group(2))
    if "/course/view.php" in url:
        return "course_event", None
    return "unknown", None


def norm_title(title: str) -> str:
    return _WS_RE.sub(" ", title).strip().casefold()


# ── iCal ───────────────────────────────────────────────────


def _ical_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, list):
        return ", ".join(_ical_text(v) for v in value)
    cats = getattr(value, "cats", None)
    if cats is not None:
        return ", ".join(_ical_text(c) for c in cats)
    return _ICAL_ESCAPE_RE.sub(lambda m: "\n" if m.group(1) in "nN" else m.group(1), str(value))


def _to_kst(value: date | datetime) -> tuple[datetime, bool]:
    """(KST datetime, 날짜만인지). 날짜만이면 Moodle이 UTC 날짜로 내보낸 것으로 본다."""
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=_UTC)
        return value.astimezone(TZ), False
    return datetime.combine(value, time(0), tzinfo=_UTC).astimezone(TZ), True


def parse_ical(text_: str) -> list[Deadline]:
    """iCal 내보내기를 Deadline 목록으로 바꾼다. UID는 고유하지 않을 수 있다."""
    cal = Calendar.from_ical(text_)
    out: list[Deadline] = []
    for ev in cal.walk("VEVENT"):
        dtstart = ev.get("dtstart")
        if dtstart is None:
            continue
        start, date_only = _to_kst(dtstart.dt)
        dtend = ev.get("dtend")
        if dtend is not None:
            end, _ = _to_kst(dtend.dt)
        else:
            end = start + timedelta(days=1) if date_only else start
        summary = _ical_text(ev.get("summary")).strip()
        url = _ical_text(ev.get("url")).strip() or None
        description = _ical_text(ev.get("description"))
        uid = _ical_text(ev.get("uid"))

        kind, cmid = _kind_from_url(url)
        if kind == "unknown":
            kind, cmid = _kind_from_url(description)
            if kind == "unknown":
                kind, cmid = _kind_from_url(uid)
        if kind == "unknown" and _QUIZ_SUMMARY_RE.search(summary):
            kind = "quiz"
        if url is None and cmid is not None and kind in _KNOWN_MODS.values():
            url = abs_url(f"/mod/{kind}/view.php?id={cmid}")

        out.append(
            Deadline(
                uid=uid,
                title=summary,
                course=_ical_text(ev.get("categories")).strip() or None,
                start=start,
                end=end,
                date_only=date_only,
                kind=kind,
                cmid=cmid,
                url=url,
                source="ical",
            )
        )
    return out


# ── 예정된 일정 ─────────────────────────────────────────────


def parse_upcoming(html: str) -> list[Deadline]:
    """`/calendar/view.php?view=upcoming`의 이벤트. 시각은 날짜 링크의 `time=` 값으로 읽는다."""
    tree = parse(html)
    out: list[Deadline] = []
    for ev in tree.css(".eventlist .event"):
        ref = ev.css_first("h3.referer a[href]")
        title_node = ref or ev.css_first("h3")
        title = text(title_node)
        url = abs_url(ref.attributes.get("href") or "") if ref is not None else None
        kind, cmid = _kind_from_url(url)

        course_a = ev.css_first(".course a[href]")
        course = text(course_a) or None
        course_id = (
            query_int(course_a.attributes.get("href") or "", "id") if course_a is not None else None
        )
        if url is None and course_id is not None and course_id != 1:
            kind = "course_event"

        stamps: list[datetime] = []
        for a in ev.css(".date a[href]"):
            t = query_int(a.attributes.get("href") or "", "time")
            if t is not None:
                stamps.append(datetime.fromtimestamp(t, tz=TZ))
        if not stamps:
            continue
        out.append(
            Deadline(
                uid=ev.attributes.get("id") or "",
                title=title,
                course=course,
                course_id=course_id,
                start=min(stamps),
                end=max(stamps),
                kind=kind,
                cmid=cmid,
                url=url,
                source="upcoming",
            )
        )
    return out


def _same_event(ical: Deadline, up: Deadline) -> bool:
    if ical.cmid is not None and ical.cmid == up.cmid:
        return True
    if norm_title(ical.title) != norm_title(up.title):
        return False
    if ical.date_only:
        return ical.start <= up.end < ical.end
    return abs((ical.end - up.end).total_seconds()) <= 60


def merge_deadlines(ical: list[Deadline], upcoming: list[Deadline]) -> list[Deadline]:
    """iCal과 예정된 일정을 합친다. 겹치면 시각·cmid가 정확한 예정된 일정 쪽을 쓴다."""
    merged: list[Deadline] = []
    used: set[int] = set()
    for item in ical:
        match = next(
            (i for i, up in enumerate(upcoming) if i not in used and _same_event(item, up)), None
        )
        if match is None:
            merged.append(item)
            continue
        used.add(match)
        up = upcoming[match]
        merged.append(
            up.model_copy(
                update={
                    "course": up.course or item.course,
                    "kind": up.kind if up.kind != "unknown" else item.kind,
                    "cmid": up.cmid if up.cmid is not None else item.cmid,
                    "url": up.url or item.url,
                    "source": "ical+upcoming",
                }
            )
        )
    merged.extend(up for i, up in enumerate(upcoming) if i not in used)
    return merged


# ── 과제 ───────────────────────────────────────────────────

_STATUS_LABELS = {
    "submission": ["제출 여부", "Submission status"],
    "grading": ["채점 상황", "Grading status"],
    "due": ["종료 일시", "마감 일시", "Due date"],
    "remaining": ["마감까지 남은 기한", "남은 기한", "Time remaining"],
    "modified": ["최종 수정 일시", "Last modified"],
    "attempt": ["시도 수", "Attempt number"],
    "group": ["그룹", "Group"],
}
_GRADER_LABELS = {
    "participants": ["대상자 수", "Participants"],
    "submitted": ["과제 제출한 대상자 수", "Submitted"],
    "needs_grading": ["채점이 필요한 제출물", "Needs grading"],
    "due": ["종료 일시", "마감 일시", "Due date"],
    "remaining": ["마감까지 남은 기한", "남은 기한", "Time remaining"],
}
_TIMING_CLASSES: tuple[tuple[str, Timing], ...] = (
    ("earlysubmission", "early"),
    ("latesubmission", "late"),
    ("overdue", "overdue"),
)


def _int_or_none(s: str) -> int | None:
    s = s.replace(",", "").strip()
    return int(s) if s.isdigit() else None


def _is_submission_row(value: LexborNode) -> bool:
    """제출 여부 값: 채점 상황 span 밖에 놓인 상태 칩."""
    for label in value.css("label.csms-chips-status"):
        parent = label.parent
        classes = (parent.attributes.get("class") or "") if parent is not None else ""
        if "submissiongraded" not in classes and "submissionnotgraded" not in classes:
            return True
    return False


def _parse_grader(region: LexborNode) -> tuple[GraderSummary, datetime | None, str | None]:
    pairs = _pairs(region.css_first(".gradingsummary"))
    summary = GraderSummary()
    due: datetime | None = None
    remaining: str | None = None
    numbers: list[int | None] = []
    for label, value in pairs:
        key = match_label(label, _GRADER_LABELS)
        val = text(value)
        if key == "due" or (key is None and parse_dt(val)):
            due = parse_dt(val)
        elif key == "remaining":
            remaining = val or None
        elif key in ("participants", "submitted", "needs_grading"):
            setattr(summary, key, _int_or_none(val))
        elif key is None and _int_or_none(val) is not None:
            numbers.append(_int_or_none(val))
    # 라벨이 바뀌어도 숫자 항목 순서(대상자, 제출, 채점 필요)로 보완한다.
    for key, num in zip(("participants", "submitted", "needs_grading"), numbers, strict=False):
        if getattr(summary, key) is None:
            setattr(summary, key, num)
    return summary, due, remaining


_EXT_RE = re.compile(r"\.([A-Za-z0-9]{1,10})$")
_GRADED_BY_LABELS = ("채점자", "graded by")


def _file_types(names: list[str]) -> list[str]:
    """파일명 목록 → 소문자 확장자 목록(중복 제거, 순서 유지). 확장자가 없으면 넣지 않는다."""
    types: list[str] = []
    for name in names:
        m = _EXT_RE.search(name.strip())
        if m and (ext := m.group(1).lower()) not in types:
            types.append(ext)
    return types


def _parse_feedback(region: LexborNode) -> tuple[str | None, str | None]:
    box = region.css_first(".feedback")
    if box is None:
        return None, None
    grade: str | None = None
    grade_box = box.css_first(".lxp-grade-box")
    if grade_box is not None:
        m = _GRADE_RE.search(text(grade_box))
        grade = f"{m.group(1)} / {m.group(2)}" if m else (text(grade_box) or None)
    comments: list[str] = []
    for label, value in _pairs(box):
        if label.strip().rstrip(":：").strip().lower() in _GRADED_BY_LABELS:
            continue  # 채점자 이름(링크·사진이 없어도 라벨로 거른다)
        if value.css_first("img.userpicture") is not None or any(
            "/user/" in (a.attributes.get("href") or "") for a in value.css("a[href]")
        ):
            continue  # 채점자 이름
        val = text(value)
        if not val or parse_dt(val) is not None:
            continue  # 채점 일시
        comments.append(val)
    return grade, "\n".join(comments) or None


def parse_assignment(html: str, now: datetime | None = None) -> Assignment:
    """과제 페이지. 학생 화면이면 제출 상태를, 채점자 화면이면 요약 수치만 담는다."""
    tree = parse(html)
    region = tree.css_first("#region-main") or tree.body
    if region is None:
        region = tree.root
    assert region is not None
    body = tree.body
    intro_node = region.css_first("#intro")
    intro_text_node = intro_node.css_first(".no-overflow") if intro_node is not None else None
    intro_files = (
        [text(a) for a in intro_node.css(".lxp-files-list a.text-truncate")]
        if intro_node is not None
        else []
    )
    base = {
        "cmid": _body_int(body, "cmid-"),
        "course_id": _body_int(body, "course-"),
        "title": text(region.css_first("h2")),
        "intro": text(intro_text_node or intro_node),
        "intro_files": [f for f in intro_files if f],
    }

    status = region.css_first(".submissionstatustable")
    if status is None and region.css_first(".gradingsummary") is not None:
        summary, due, remaining = _parse_grader(region)
        return Assignment(
            **base,
            role="grader",
            due=due,
            time_remaining_text=remaining,
            grader_summary=summary,
        )

    fields: dict[str, LexborNode] = {}
    submitted: bool | None = None
    for label, value in _pairs(status):
        key = match_label(label, _STATUS_LABELS)
        if key is None and submitted is None and _is_submission_row(value):
            key = "submission"
        if key is not None and key not in fields:
            fields[key] = value
    sub_node = fields.get("submission")
    if sub_node is not None:
        submitted = sub_node.css_first(".csms-chips-status-dot-complete") is not None

    graded = status is not None and status.css_first(".submissiongraded") is not None

    def field_text(key: str) -> str | None:
        node = fields.get(key)
        val = text(node) if node is not None else ""
        return val if val and val != "-" else None

    due = parse_dt(field_text("due") or "")
    timing: Timing | None = None
    remaining_node = fields.get("remaining")
    for cls, value in _TIMING_CLASSES:
        node = status.css_first(f".{cls}") if status is not None else None
        if node is not None:
            timing = value
            if remaining_node is None:
                remaining_node = node
            break
    if timing is None:
        now = now or datetime.now(TZ)
        if due is not None and now >= due:
            timing = "on_time" if submitted else "overdue"
        else:
            timing = "open"

    files = (
        [name for a in status.css(".lxp-files-list a.text-truncate") if (name := text(a))]
        if status is not None
        else []
    )
    grade, feedback = _parse_feedback(region)
    remaining_text = text(remaining_node) if remaining_node is not None else ""

    return Assignment(
        **base,
        role="student",
        submitted=bool(submitted),
        graded=graded,
        timing=timing,
        due=due,
        time_remaining_text=remaining_text or None,
        last_modified=parse_dt(field_text("modified") or ""),
        attempt_text=field_text("attempt"),
        group=field_text("group"),
        file_count=len(files),
        file_types=_file_types(files),
        grade=grade,
        grade_feedback=feedback,
    )


# ── 퀴즈·VOD 목록 ───────────────────────────────────────────


def _index_rows(html: str) -> list[tuple[list[LexborNode], LexborNode]]:
    """(셀 목록, 이름 링크) 쌍. 구분선 행과 링크 없는 행은 건너뛴다."""
    tree = parse(html)
    rows: list[tuple[list[LexborNode], LexborNode]] = []
    for tr in tree.css("table.generaltable tbody tr"):
        cells = tr.css("td")
        link = tr.css_first("td a[href]")
        if len(cells) < 2 or link is None:
            continue
        rows.append((cells, link))
    return rows


def _cell(cells: list[LexborNode], cls: str) -> LexborNode | None:
    for c in cells:
        if cls in (c.attributes.get("class") or "").split():
            return c
    return None


def _cmid(link: LexborNode) -> int | None:
    return query_int(link.attributes.get("href") or "", "id")


def parse_quiz_index(html: str) -> list[QuizItem]:
    """`/mod/quiz/index.php?id=` 표: 주차(c0), 이름(링크), 종료 일시, 성적(마지막 열)."""
    out: list[QuizItem] = []
    for cells, link in _index_rows(html):
        week = text(_cell(cells, "c0") or cells[0])
        closes: datetime | None = None
        for c in cells:
            if c.css_first("a") is None and (dt := parse_dt(text(c))) is not None:
                closes = dt
                break
        last = cells[-1]
        grade: str | None = None
        if last.css_first("a") is None and parse_dt(text(last)) is None and len(cells) > 2:
            grade = text(last) or None
        out.append(
            QuizItem(week=week, name=text(link), cmid=_cmid(link), closes=closes, grade=grade)
        )
    return out


def parse_vod_index(html: str) -> list[VodItem]:
    """`/mod/vod/index.php?id=` 표: 주차(c0), 이름(링크), 설명(마지막 열)."""
    out: list[VodItem] = []
    for cells, link in _index_rows(html):
        week = text(_cell(cells, "c0") or cells[0])
        last = cells[-1]
        description = text(last) if last.css_first("a") is None else ""
        out.append(VodItem(week=week, name=text(link), cmid=_cmid(link), description=description))
    return out


# ── 도구 반환 모델 ───────────────────────────────────────────


class DeadlineList(BaseModel):
    deadlines: list[Deadline]
    notes: list[str] = []


TodoStatus = Literal["not_submitted", "unchecked_kind", "unchecked_limit", "unchecked_error"]


class TodoItem(BaseModel):
    """남은 할 일 한 건. `status`가 unchecked_*이면 제출 여부를 확인하지 못한 것이다."""

    title: str
    course: str | None = None
    due: datetime
    date_only: bool = False
    kind: Kind
    cmid: int | None = None
    url: str | None = None
    status: TodoStatus
    note: str | None = None
    time_remaining_text: str | None = None


class TodoList(BaseModel):
    items: list[TodoItem]
    checked: int
    skipped_submitted: int = 0
    skipped_grader: int = 0
    notes: list[str] = []
