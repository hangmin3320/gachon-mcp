"""로그인한 사용자 본인 이름을 페이지 헤더에서 읽는다.

이름은 도구 출력에서 `(본인)`으로 가리는 데만 쓴다(`privacy.py`). 출력으로 내보내지 않는다.
"""

from __future__ import annotations

from gachon_mcp.parsers._base import parse, text

_SELECTORS = (
    ".user-info-picture h4",
    "li.user-info-menu a.user-info-popover",
)


def parse_own_name(html: str) -> str | None:
    """헤더 사용자 메뉴에서 본인 이름을 찾는다. 없거나 2자 미만이면 None."""
    tree = parse(html)
    for selector in _SELECTORS:
        name = text(tree.css_first(selector))
        if len(name) >= 2:
            return name
    return None
