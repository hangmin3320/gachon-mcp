"""OS 키체인(keyring)에 세션 쿠키와 iCal URL을 저장한다.

값은 로그로 남기거나 출력하지 않는다.
"""

from __future__ import annotations

import contextlib

import keyring
from keyring.errors import PasswordDeleteError

SERVICE = "gachon-mcp"
_SESSION_KEY = "moodle-session"
_ICAL_KEY = "ical-url"


def save_session(cookie_value: str) -> None:
    keyring.set_password(SERVICE, _SESSION_KEY, cookie_value)


def load_session() -> str | None:
    return keyring.get_password(SERVICE, _SESSION_KEY) or None


def save_ical_url(url: str) -> None:
    keyring.set_password(SERVICE, _ICAL_KEY, url)


def load_ical_url() -> str | None:
    return keyring.get_password(SERVICE, _ICAL_KEY) or None


def clear() -> None:
    """세션과 iCal URL을 모두 지운다. 없어도 오류를 내지 않는다."""
    for key in (_SESSION_KEY, _ICAL_KEY):
        with contextlib.suppress(PasswordDeleteError):
            keyring.delete_password(SERVICE, key)
