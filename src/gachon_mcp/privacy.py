"""출력 직전 개인정보 안전망.

`gachon_tool`이 모든 도구 반환값의 문자열에 `scrub`을 적용한다. 다음을 가린다.

- 휴대폰 번호(`010-1234-5678`, `010.1234.5678`, `01012345678`, `+82 10-1234-5678` 등) → `[전화번호]`
- IPv4 주소 → `[IP]`
- 이메일 주소 → `[이메일]`. 교수 이메일도 함께 가려진다.
- 학번으로 보이는 숫자(`19`·`20`으로 시작하는 8~10자리) → `[학번]`. 공지·자료 본문, 첨부 이름,
  제출 파일명에 섞인 다른 학생 학번을 막는다. 일부러 넉넉하게 가리므로 같은 모양의 다른 숫자도
  가려질 수 있다. 다음은 남긴다.
  - 앞뒤가 숫자이거나 `- . / : =`로 이어진 숫자(날짜 `2026-12-22`, 시각, 버전, 쿼리 값). 뒤의 `.`은
    숫자가 이어질 때만 막는다(`2026XXXXXX.pdf` 같은 파일명은 가린다).
  - 구분자 없는 8자리 중 유효한 `YYYYMMDD` 날짜(월 01~12, 일 01~31).
  - `http://`, `https://`, `www.`로 시작하는 URL 안의 숫자. 링크가 깨지지 않게 한다.
  - 환경변수 `GACHON_MCP_KEEP_IDS=1`이면 학번 마스킹을 끈다.

다른 학생의 **이름**은 구조 없이 가릴 수 없다. 이름처럼 구조로 판별해야 하는 정보는 파서가 버린다.
"""

from __future__ import annotations

import os
import re
from typing import Any

from pydantic import BaseModel

KEEP_IDS_ENV = "GACHON_MCP_KEEP_IDS"

_PHONE_RE = re.compile(
    r"(?<![\d+])(?:\+82[- .]?(?:\(0\))?1|01)[016789][- .]?\d{3,4}[- .]?\d{4}(?!\d)"
)
_IPV4_RE = re.compile(
    r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)(?![\d.])"
)
_EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_STUDENT_ID_RE = re.compile(r"(?<![\d\-./:=])(?:19|20)\d{6,8}(?![\d\-/:=]|\.\d)")
_URL_RE = re.compile(r"(?:https?://|www\.)[^\s<>\"'()\[\]{}]+", re.I)


def _is_date(digits: str) -> bool:
    """구분자 없는 8자리가 YYYYMMDD(월 01~12, 일 01~31)로 읽히면 True."""
    if len(digits) != 8:
        return False
    month, day = int(digits[4:6]), int(digits[6:8])
    return 1 <= month <= 12 and 1 <= day <= 31


def _mask_id(m: re.Match[str]) -> str:
    return m.group(0) if _is_date(m.group(0)) else "[학번]"


def _mask_ids(text: str) -> str:
    """URL 바깥 부분에서만 학번을 가린다."""
    out: list[str] = []
    pos = 0
    for url in _URL_RE.finditer(text):
        out.append(_STUDENT_ID_RE.sub(_mask_id, text[pos : url.start()]))
        out.append(url.group(0))
        pos = url.end()
    out.append(_STUDENT_ID_RE.sub(_mask_id, text[pos:]))
    return "".join(out)


def scrub(text: str) -> str:
    text = _EMAIL_RE.sub("[이메일]", text)
    text = _PHONE_RE.sub("[전화번호]", text)
    text = _IPV4_RE.sub("[IP]", text)
    if os.environ.get(KEEP_IDS_ENV) != "1":
        text = _mask_ids(text)
    return text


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
