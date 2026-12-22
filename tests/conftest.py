"""공용 테스트 fixture.

- 실제 키체인을 건드리지 않도록 메모리 keyring 백엔드를 자동으로 쓴다.
- 캐시 디렉터리(config.cache_dir)는 테스트마다 tmp_path로 돌린다.
- 실사이트에 요청하지 않는다. 네트워크는 respx로 모킹한다.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import NoReturn

import keyring
import pytest
import respx
from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError

from gachon_mcp import config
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
def no_real_browser(monkeypatch: pytest.MonkeyPatch) -> None:
    """테스트가 실제 브라우저를 띄우거나 실사이트에 접속하지 않게 막는다.

    브라우저 동작이 필요한 테스트는 `browser_login.interactive_login` 등을 직접 monkeypatch한다.
    """
    import playwright.async_api

    def _blocked(*args: object, **kwargs: object) -> NoReturn:
        raise RuntimeError("테스트에서 실제 브라우저(Playwright)를 띄우지 않습니다.")

    monkeypatch.setattr(playwright.async_api, "async_playwright", _blocked)


@pytest.fixture(autouse=True)
def isolated_cache_dir(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """모든 테스트에서 캐시 디렉터리를 tmp_path로 돌린다. 실제 사용자 캐시를 건드리지 않는다."""
    monkeypatch.setattr(config, "cache_dir", lambda: tmp_path)
    return tmp_path


@pytest.fixture(autouse=True)
def memory_keyring() -> Iterator[MemoryKeyring]:
    previous = keyring.get_keyring()
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    try:
        yield backend
    finally:
        keyring.set_keyring(previous)


@pytest.fixture(autouse=True)
def reset_own_name() -> Iterator[None]:
    """privacy의 본인 이름 메모리 상태가 테스트 사이에 새지 않게 한다."""
    from gachon_mcp import privacy

    privacy._reset_for_tests()  # pyright: ignore[reportPrivateUsage]
    yield
    privacy._reset_for_tests()  # pyright: ignore[reportPrivateUsage]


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
