"""출력 직전 개인정보 안전망.

휴대폰 번호와 IPv4 주소, 로그인한 사용자 본인 이름을 가린다.
학번은 형식이 자주 바뀌어 검사하지 않는다(AGENTS.md §4).
학번·이름처럼 구조로 판별해야 하는 정보는 파서가 버린다.

본인 이름은 페이지 헤더에서 읽어(`http.CyberCampusClient.get_html`) 프로세스 메모리와
키체인(`store.own_name`)에 둔다. 새 프로세스에서는 처음 가릴 때 키체인에서 한 번 불러온다.
그래서 iCal만 쓰는 도구나 캐시된 자료 본문도 사이트 요청 없이 가려진다.
"""

from __future__ import annotations

import contextlib
import re
import threading
from typing import Any

from pydantic import BaseModel

_PHONE_RE = re.compile(r"(?<!\d)01[016789][- ]?\d{3,4}[- ]?\d{4}(?!\d)")
_IPV4_RE = re.compile(
    r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?![\d.])"
)

OWN_NAME_MASK = "(본인)"

_lock = threading.Lock()
_own_name: str | None = None
_loaded = False  # 키체인에서 이미 불러왔거나 직접 설정했는가


def _normalize_name(name: str | None) -> str | None:
    if name is None:
        return None
    name = " ".join(name.split())
    return name if len(name) >= 2 else None


def set_own_name(name: str | None) -> None:
    """본인 이름을 메모리에 둔다. 2자 미만이나 None이면 가리기를 끈다."""
    global _own_name, _loaded
    with _lock:
        _own_name = _normalize_name(name)
        _loaded = True


def get_own_name() -> str | None:
    """메모리의 본인 이름. 처음 부를 때 키체인에서 불러온다. 키체인 오류는 없음으로 본다."""
    global _own_name, _loaded
    with _lock:
        if not _loaded:
            _loaded = True
            from gachon_mcp.auth import store  # store가 이 모듈을 import하므로 지연 import

            with contextlib.suppress(Exception):
                _own_name = _normalize_name(store.load_own_name())
        return _own_name


def clear_own_name() -> None:
    """메모리에서 본인 이름을 지운다(logout). 키체인을 다시 읽지 않는다."""
    set_own_name(None)


def _reset_for_tests() -> None:
    """메모리 상태를 처음(키체인 미조회)으로 되돌린다. 테스트 전용."""
    global _own_name, _loaded
    with _lock:
        _own_name = None
        _loaded = False


def scrub(text: str) -> str:
    text = _PHONE_RE.sub("[전화번호]", text)
    text = _IPV4_RE.sub("[IP]", text)
    name = get_own_name()
    if name:
        text = text.replace(name, OWN_NAME_MASK)
    return text


scrub_text = scrub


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
