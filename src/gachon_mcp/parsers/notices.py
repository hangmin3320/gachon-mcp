"""공지 파서 (담당: notices 워커).

담당 페이지:
- `/mod/ubboard/my.php?page={n}` 전체 강좌 공지 모아보기
- `/mod/ubboard/article.php?id={cmid}&bwid={articleId}` 게시글 본문과 첨부

공지 작성자(교수·조교)는 공개 정보로 보고 이름만 담는다. 작성자 옆 괄호 속 번호(교번 등)는 버린다.
이 전제는 과목공지 게시판에서만 맞다. 게시판 종류는 게시글 페이지에 없으므로, `get_notice` 도구가
강좌 목차의 활동 아이콘(`parsers/courses.py`의 `board_kind`)으로 공지 게시판인지 먼저 확인한다.
"""

from __future__ import annotations

import re
from datetime import date, datetime

from pydantic import BaseModel
from selectolax.lexbor import LexborNode

from gachon_mcp.parsers._base import abs_url, match_label, parse, parse_dt, query_int, text

# ── 모델 ──────────────────────────────────────────────────


class NoticeSummary(BaseModel):
    number: int | None
    course_title: str | None
    course_code: str | None
    title: str
    author: str
    posted: date | None
    views: int | None
    board_cmid: int
    article_id: int
    url: str


class NoticePage(BaseModel):
    items: list[NoticeSummary]
    page: int
    last_page: int | None
    total: int | None = None


class Attachment(BaseModel):
    name: str
    url: str
    size: str | None = None


class Notice(BaseModel):
    title: str
    author: str
    posted: datetime | None
    body: str
    attachments: list[Attachment]


# ── 목록 ──────────────────────────────────────────────────

# `<colgroup><col class="number">…` 클래스로 먼저 판정하고, 없으면 헤더 라벨(한·영)로 판정한다.
_COL_CLASSES = {"number": "number", "writer": "author", "date": "posted", "hit": "views"}
_HEADER_LABELS: dict[str, list[str]] = {
    "number": ["번호", "No", "No.", "Number", "#"],
    "title": ["제목", "Subject", "Title"],
    "author": ["작성자", "Writer", "Author", "Posted by"],
    "posted": ["작성일", "Date", "Posted", "Created"],
    "views": ["조회수", "조회", "Views", "Hits", "Hit", "Read"],
}

_COURSE_RE = re.compile(r"^\[(?P<inner>.*)\]$", re.S)
_COURSE_CODE_RE = re.compile(r"^(?P<title>.*?)\s*\((?P<code>\d+_\d+)\)$", re.S)
_INT_RE = re.compile(r"-?\d[\d,]*")
_DATE_RE = re.compile(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})")
_PAGES_RE = re.compile(r"(\d+)\s*/\s*(\d+)")


def _to_int(s: str) -> int | None:
    m = _INT_RE.search(s)
    if not m:
        return None
    return int(m.group(0).replace(",", ""))


def _to_date(s: str) -> date | None:
    m = _DATE_RE.search(s)
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def _column_map(table: LexborNode) -> dict[str, int]:
    """열 이름 → 열 위치. colgroup 클래스를 먼저 보고, 빠진 것은 헤더 라벨로 채운다."""
    columns: dict[str, int] = {}
    for i, col in enumerate(table.css("colgroup col")):
        classes = (col.attributes.get("class") or "").split()
        for cls in classes:
            key = _COL_CLASSES.get(cls)
            if key and key not in columns:
                columns[key] = i
    for i, th in enumerate(table.css("thead th")):
        key = match_label(text(th), _HEADER_LABELS)
        if key and key not in columns:
            columns[key] = i
    return columns


def _split_course(label: str) -> tuple[str | None, str | None]:
    """'[과목명 (12345_001)]' → ('과목명', '12345_001'). 학수번호가 없으면 (과목명, None)."""
    m = _COURSE_RE.match(label.strip())
    inner = (m.group("inner") if m else label).strip()
    if not inner:
        return None, None
    m2 = _COURSE_CODE_RE.match(inner)
    if m2:
        return m2.group("title").strip() or None, m2.group("code")
    return inner, None


def _parse_row(row: LexborNode, columns: dict[str, int]) -> NoticeSummary | None:
    cells = row.css("td")
    link = row.css_first("a[href*='bwid=']")
    if link is None:
        return None
    href = link.attributes.get("href") or ""
    url = abs_url(href)
    board_cmid = query_int(url, "id")
    article_id = query_int(url, "bwid")
    if board_cmid is None or article_id is None:
        return None

    course_title: str | None = None
    course_code: str | None = None
    strong = link.css_first("strong")
    title = text(link)
    if strong is not None:
        prefix = text(strong)
        course_title, course_code = _split_course(prefix)
        if title.startswith(prefix):
            title = title[len(prefix) :].strip()

    def cell(key: str) -> str:
        idx = columns.get(key)
        if idx is None or idx >= len(cells):
            return ""
        return text(cells[idx])

    return NoticeSummary(
        number=_to_int(cell("number")),
        course_title=course_title,
        course_code=course_code,
        title=title,
        author=cell("author"),
        posted=_to_date(cell("posted")),
        views=_to_int(cell("views")),
        board_cmid=board_cmid,
        article_id=article_id,
        url=url,
    )


def _page_info(tree_root: LexborNode) -> tuple[int, int | None]:
    """현재·마지막 페이지. `.paging_info .tp`("1 / 5")를 먼저 보고, 없으면 `.pagination`."""
    tp = tree_root.css_first(".paging_info .tp")
    if tp is not None:
        m = _PAGES_RE.search(text(tp))
        if m:
            return int(m.group(1)), int(m.group(2))

    page = 1
    last: int | None = None
    pagination = tree_root.css_first(".pagination")
    if pagination is not None:
        active = pagination.css_first("li.active")
        if active is not None:
            n = _to_int(text(active))
            if n is not None:
                page = n
        numbers = [page]
        for a in pagination.css("a"):
            href = a.attributes.get("href") or ""
            n = query_int(abs_url(href), "page") if "page=" in href else None
            if n is None and text(a).isdigit():
                n = int(text(a))
            if n is not None:
                numbers.append(n)
        last = max(numbers)
    return page, last


def parse_notice_list(html: str) -> NoticePage:
    """`/mod/ubboard/my.php`(전체 강좌 공지 모아보기)의 목록과 페이지 정보."""
    tree = parse(html)
    root = tree.body or tree.root
    items: list[NoticeSummary] = []
    page, last_page = (1, None)
    total: int | None = None
    if root is not None:
        table = root.css_first("table.ubboard_table") or root.css_first(".ubboard_list table")
        if table is not None:
            columns = _column_map(table)
            for row in table.css("tbody tr"):
                item = _parse_row(row, columns)
                if item is not None:
                    items.append(item)
        page, last_page = _page_info(root)
        tc = root.css_first(".paging_info .tc span") or root.css_first(".paging_info .tc")
        if tc is not None:
            total = _to_int(text(tc))
    return NoticePage(items=items, page=page, last_page=last_page, total=total)


# ── 본문 ──────────────────────────────────────────────────

_PAREN_NUM_RE = re.compile(r"\s*\(\s*\d+\s*\)\s*$")
_SIZE_RE = re.compile(r"\(?\s*(\d+(?:\.\d+)?\s*[KMGT]?B)\s*\)?", re.I)
_BLOCK_TAGS = frozenset(
    {"p", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote", "pre", "table"}
)
_BLANKS_RE = re.compile(r"\n{3,}")
_HSPACE_RE = re.compile(r"[ \t\r\f\v ]+")


def _info_value(node: LexborNode | None) -> str:
    """`<span class="title">라벨</span> : 값` → 값. 라벨 span과 앞의 콜론을 뗀다."""
    if node is None:
        return ""
    label = node.css_first(".title")
    full = text(node)
    if label is not None:
        lt = text(label)
        if full.startswith(lt):
            full = full[len(lt) :]
    return full.strip().lstrip(":：").strip()


def _block_text(node: LexborNode) -> str:
    """줄바꿈을 보존해 본문 텍스트를 만든다. `<br>`과 블록 요소 경계를 줄바꿈으로 본다."""
    parts: list[str] = []

    def walk(n: LexborNode) -> None:
        child = n.child
        while child is not None:
            tag = child.tag
            if tag == "-text":
                parts.append(child.text_content or "")
            elif tag == "br":
                parts.append("\n")
            elif tag in ("script", "style"):
                pass
            else:
                block = tag in _BLOCK_TAGS
                if block:
                    parts.append("\n")
                walk(child)
                if block:
                    parts.append("\n")
            child = child.next

    walk(node)
    lines = [_HSPACE_RE.sub(" ", line).strip() for line in "".join(parts).split("\n")]
    return _BLANKS_RE.sub("\n\n", "\n".join(lines)).strip()


def _attachments(view: LexborNode) -> list[Attachment]:
    result: list[Attachment] = []
    seen: set[str] = set()
    for a in view.css(".files a[href*='pluginfile']"):
        url = abs_url(a.attributes.get("href") or "")
        if url in seen:
            continue
        seen.add(url)
        name = text(a)
        size: str | None = None
        parent = a.parent
        if parent is not None:
            rest = text(parent).replace(name, "", 1)
            m = _SIZE_RE.search(rest)
            if m:
                size = m.group(1)
        result.append(Attachment(name=name, url=url, size=size))
    return result


def parse_notice(html: str) -> Notice:
    """`/mod/ubboard/article.php`(게시글 보기)의 제목, 작성자, 작성일, 본문, 첨부 목록."""
    tree = parse(html)
    view = tree.css_first(".ubboard_view")
    if view is None:
        return Notice(title="", author="", posted=None, body="", attachments=[])
    title = text(view.css_first(".subject h3") or view.css_first(".subject"))
    author = _PAREN_NUM_RE.sub("", _info_value(view.css_first(".info .writer"))).strip()
    posted = parse_dt(_info_value(view.css_first(".info .date")))
    body_node = view.css_first(".content .text_to_html") or view.css_first(".content")
    body = _block_text(body_node) if body_node is not None else ""
    return Notice(
        title=title,
        author=author,
        posted=posted,
        body=body,
        attachments=_attachments(view),
    )


def parse_article_context(html: str) -> tuple[int | None, int | None]:
    """게시글 페이지 `<body>` 클래스의 `course-NNN`, `cmid-NNN` → (강좌 id, 게시판 cmid)."""
    tree = parse(html)
    course_id: int | None = None
    cmid: int | None = None
    if tree.body is not None:
        for cls in (tree.body.attributes.get("class") or "").split():
            if cls.startswith("course-") and cls[7:].isdigit() and course_id is None:
                course_id = int(cls[7:])
            elif cls.startswith("cmid-") and cls[5:].isdigit() and cmid is None:
                cmid = int(cls[5:])
    return course_id, cmid


# ── 검색 폼 ────────────────────────────────────────────────


def parse_course_filter(html: str) -> dict[int, str | None]:
    """my.php 검색 폼의 강좌 선택지(`select[name=mc]`)에서 강좌 id → 학수번호를 만든다.

    학수번호가 없는 강좌(비교과 등)는 None이다.
    """
    tree = parse(html)
    result: dict[int, str | None] = {}
    for opt in tree.css("select[name='mc'] option"):
        value = (opt.attributes.get("value") or "").strip()
        if not value.isdigit():
            continue
        _, code = _split_course(text(opt))
        result[int(value)] = code
    return result
