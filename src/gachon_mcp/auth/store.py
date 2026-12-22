"""OS 키체인(keyring)에 세션 쿠키, iCal URL, 본인 이름(출력 가리기용)을 저장한다.

값은 로그로 남기거나 출력하지 않는다.
"""

from __future__ import annotations

import contextlib

import keyring
from keyring.errors import PasswordDeleteError

from gachon_mcp import privacy

SERVICE = "gachon-mcp"
_SESSION_KEY = "moodle-session"
_ICAL_KEY = "ical-url"
_OWN_NAME_KEY = "own_name"


def save_session(cookie_value: str) -> None:
    keyring.set_password(SERVICE, _SESSION_KEY, cookie_value)


def load_session() -> str | None:
    return keyring.get_password(SERVICE, _SESSION_KEY) or None


def save_ical_url(url: str) -> None:
    keyring.set_password(SERVICE, _ICAL_KEY, url)


def load_ical_url() -> str | None:
    return keyring.get_password(SERVICE, _ICAL_KEY) or None


def save_own_name(name: str) -> None:
    """도구 출력에서 가릴 본인 이름. 출력이나 로그로 내보내지 않는다."""
    keyring.set_password(SERVICE, _OWN_NAME_KEY, name)


def load_own_name() -> str | None:
    return keyring.get_password(SERVICE, _OWN_NAME_KEY) or None


def clear_own_name() -> None:
    with contextlib.suppress(PasswordDeleteError):
        keyring.delete_password(SERVICE, _OWN_NAME_KEY)


def clear() -> None:
    """세션, iCal URL, 본인 이름을 모두 지운다. 없어도 오류를 내지 않는다."""
    for key in (_SESSION_KEY, _ICAL_KEY, _OWN_NAME_KEY):
        with contextlib.suppress(PasswordDeleteError):
            keyring.delete_password(SERVICE, key)
    privacy.clear_own_name()
