"""공용 테스트 fixture.

- 실제 키체인을 건드리지 않도록 메모리 keyring 백엔드를 자동으로 쓴다.
- 실사이트에 요청하지 않는다. 네트워크는 respx로 모킹한다.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import keyring
import pytest
import respx
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

from gachon_mcp.config import BASE_URL

FIXTURES_DIR = Path(__file__).parent / "fixtures"


class MemoryKeyring(KeyringBackend):
    priority = 1  # type: ignore[assignment]

    def __init__(self) -> None:
        super().__init__()
        self.store: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.store.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.store[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        try:
            del self.store[(service, username)]
        except KeyError:
            raise PasswordDeleteError(username) from None


@pytest.fixture(autouse=True)
def memory_keyring() -> Iterator[MemoryKeyring]:
    previous = keyring.get_keyring()
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    try:
        yield backend
    finally:
        keyring.set_keyring(previous)


@pytest.fixture
def load_fixture() -> Callable[[str], str]:
    """`tests/fixtures/` 아래 익명화된 픽스처 파일을 UTF-8 문자열로 읽는다."""

    def _load(rel: str) -> str:
        return (FIXTURES_DIR / rel).read_text(encoding="utf-8")

    return _load


@pytest.fixture
def respx_mock() -> Iterator[respx.MockRouter]:
    """BASE_URL 기준 respx 라우터. 모킹하지 않은 요청은 실패한다(실사이트 접속 방지)."""
    with respx.mock(base_url=BASE_URL, assert_all_called=False, assert_all_mocked=True) as router:
        yield router
