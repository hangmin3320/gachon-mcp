"""출력 직전 개인정보 안전망.

휴대폰 번호와 IPv4 주소를 가린다. 학번은 형식이 자주 바뀌어 검사하지 않는다(AGENTS.md §4).
학번·이름처럼 구조로 판별해야 하는 정보는 파서가 버린다.
"""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel

_PHONE_RE = re.compile(r"(?<!\d)01[016789][- ]?\d{3,4}[- ]?\d{4}(?!\d)")
_IPV4_RE = re.compile(
    r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?![\d.])"
)


def scrub(text: str) -> str:
    text = _PHONE_RE.sub("[전화번호]", text)
    return _IPV4_RE.sub("[IP]", text)


def scrub_obj(obj: Any) -> Any:
    """dict, list, tuple, str, pydantic 모델을 재귀로 훑어 문자열을 scrub한다."""
    if isinstance(obj, str):
        return scrub(obj)
    if isinstance(obj, BaseModel):
        return scrub_obj(obj.model_dump(mode="json"))
    if isinstance(obj, dict):
        return {k: scrub_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [scrub_obj(v) for v in obj]
    if isinstance(obj, tuple):
        return tuple(scrub_obj(v) for v in obj)
    return obj
