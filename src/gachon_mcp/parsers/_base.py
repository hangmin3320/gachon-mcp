"""파서 공용 도우미 (계약 파일).

파서는 HTML 문자열을 받아 값을 돌려주는 순수 함수로 짠다. 셀렉터는 `parsers/` 안에만 둔다.
selectolax.lexbor(LexborHTMLParser)를 쓴다.
selectolax.parser(Modest)는 쓰지 않는다(1.0에서 import 오류).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import datetime
from urllib.parse import parse_qs, urljoin, urlsplit

from selectolax.lexbor import LexborHTMLParser, LexborNode

from gachon_mcp.config import BASE_URL, TZ

_WS_RE = re.compile(r"\s+")
_DT_FORMATS = ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M")


def parse(html: str) -> LexborHTMLParser:
    return LexborHTMLParser(html)


def text(node: LexborNode | None) -> str:
    """노드의 텍스트를 공백 정규화해 돌려준다. None이면 빈 문자열."""
    if node is None:
        return ""
    return _WS_RE.sub(" ", node.text(separator=" ")).strip()


def parse_dt(s: str) -> datetime | None:
    """'2026-12-08 22:00'(초 포함 가능)을 Asia/Seoul aware datetime으로 바꾼다. 실패 시 None."""
    s = _WS_RE.sub(" ", s).strip()
    for fmt in _DT_FORMATS:
        try:
            return datetime.strptime(s, fmt).replace(tzinfo=TZ)
        except ValueError:
            continue
    return None


def query_int(url: str, name: str) -> int | None:
    values = parse_qs(urlsplit(url).query).get(name)
    if not values:
        return None
    try:
        return int(values[0])
    except ValueError:
        return None


def _norm_label(label: str) -> str:
    return _WS_RE.sub("", label).casefold()


def match_label(label: str, table: Mapping[str, Iterable[str]]) -> str | None:
    """한·영 라벨을 키로 바꾼다. 공백과 대소문자를 무시한다.

    예: match_label("Due date", {"due": ["마감 일시", "Due date"]}) == "due"
    """
    target = _norm_label(label)
    for key, candidates in table.items():
        if any(_norm_label(c) == target for c in candidates):
            return key
    return None


def abs_url(href: str) -> str:
    """BASE_URL 기준으로 절대 URL을 만든다."""
    return urljoin(BASE_URL + "/", href)
