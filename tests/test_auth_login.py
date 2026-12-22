from __future__ import annotations

from collections.abc import Callable
from urllib.parse import parse_qs, urlsplit

import pytest
from selectolax.lexbor import LexborHTMLParser

from gachon_mcp.auth import browser_login
from gachon_mcp.auth.browser_login import (
    extract_session_cookie,
    find_ical_url,
    is_login_complete,
    normalize_ical_url,
)

BASE = "https://cyber.gachon.ac.kr"
LOGGED_IN_HTML = '<html><body><a href="/login/logout.php?sesskey=x">로그아웃</a></body></html>'
LOGIN_PAGE_HTML = '<html><body><a href="/login/index.php">로그인</a></body></html>'


# ── 쿠키 추출 ─────────────────────────────────────────────


def _cookie(name: str, domain: str, value: str = "test-cookie") -> dict[str, object]:
    return {"name": name, "value": value, "domain": domain, "path": "/"}


@pytest.mark.parametrize(
    "domain", ["cyber.gachon.ac.kr", ".cyber.gachon.ac.kr", "CYBER.gachon.ac.kr"]
)
def test_extract_session_cookie(domain: str) -> None:
    cookies = [_cookie("other", domain, "x"), _cookie("MoodleSession", domain)]
    assert extract_session_cookie(cookies) == "test-cookie"


def test_extract_session_cookie_ignores_other_hosts() -> None:
    cookies = [
        _cookie("MoodleSession", "sso.gachon.ac.kr", "sso-value"),
        _cookie("MoodleSession", ".gachon.ac.kr", "parent-value"),
        _cookie("MoodleSession", "cyber.gachon.ac.kr.evil.example", "evil"),
    ]
    assert extract_session_cookie(cookies) is None


def test_extract_session_cookie_missing_or_empty() -> None:
    assert extract_session_cookie([]) is None
    assert extract_session_cookie([_cookie("MoodleSession", "cyber.gachon.ac.kr", "")]) is None
    assert extract_session_cookie([_cookie("moodlesession", "cyber.gachon.ac.kr")]) is None


# ── 완료 판정 ─────────────────────────────────────────────


def test_is_login_complete_on_campus_page_with_logout_link() -> None:
    assert is_login_complete(BASE + "/", LOGGED_IN_HTML)
    assert is_login_complete(BASE + "/course/view.php?id=1", LOGGED_IN_HTML)


@pytest.mark.parametrize(
    ("url", "html"),
    [
        (BASE + "/login.php", LOGIN_PAGE_HTML),
        ("https://sso.gachon.ac.kr/svc/tk/Auth.do", LOGGED_IN_HTML),
        ("https://cyber.gachon.ac.kr.evil.example/", LOGGED_IN_HTML),
        ("about:blank", ""),
        # 링크가 아닌 텍스트에만 경로가 나오면 완료가 아니다
        (BASE + "/", "<html><body><p>/login/logout.php</p></body></html>"),
    ],
)
def test_is_login_complete_false(url: str, html: str) -> None:
    assert not is_login_complete(url, html)


# ── iCal URL ─────────────────────────────────────────────


def _fixture_href(load_fixture: Callable[[str], str]) -> str:
    html = load_fixture("deadlines/calendar_upcoming.html")
    node = LexborHTMLParser(html).css_first("a.ical-link")
    assert node is not None
    href = node.attributes.get("href")
    assert href
    return href


def _query(url: str) -> dict[str, list[str]]:
    return parse_qs(urlsplit(url).query)


def test_find_ical_url_from_fixture(load_fixture: Callable[[str], str]) -> None:
    url = find_ical_url(load_fixture("deadlines/calendar_upcoming.html"))
    assert url is not None
    parts = urlsplit(url)
    assert (parts.scheme, parts.hostname, parts.path) == (
        "https",
        "cyber.gachon.ac.kr",
        "/calendar/export_execute.php",
    )
    q = _query(url)
    assert q["preset_time"] == ["recentupcoming"]
    assert q["preset_what"] == ["all"]
    assert q["authtoken"] == ["TOKEN"]
    assert "&amp;" not in url


def test_normalize_ical_url_replaces_preset_time(load_fixture: Callable[[str], str]) -> None:
    href = _fixture_href(load_fixture).replace("preset_time=recentupcoming", "preset_time=monthnow")
    url = normalize_ical_url(href)
    assert url is not None
    q = _query(url)
    assert q["preset_time"] == ["recentupcoming"]
    assert q["preset_what"] == ["all"]
    assert q["userid"] == ["100000"]
    assert q["authtoken"] == ["TOKEN"]


def test_normalize_ical_url_adds_missing_preset_time_and_resolves_relative() -> None:
    url = normalize_ical_url("/calendar/export_execute.php?preset_what=all&authtoken=TOKEN")
    assert url is not None
    assert url.startswith(BASE + "/calendar/export_execute.php?")
    assert _query(url)["preset_time"] == ["recentupcoming"]


@pytest.mark.parametrize(
    "href",
    [
        "https://evil.example/calendar/export_execute.php?authtoken=TOKEN",
        "http://cyber.gachon.ac.kr/calendar/export_execute.php?authtoken=TOKEN",
        BASE + "/calendar/export.php?authtoken=TOKEN",
        BASE + "/calendar/export_execute.php?preset_what=all&preset_time=monthnow",
    ],
)
def test_normalize_ical_url_rejects(href: str) -> None:
    assert normalize_ical_url(href) is None


def test_find_ical_url_missing() -> None:
    assert find_ical_url("<html><body><a href='/calendar/view.php'>x</a></body></html>") is None


# ── 대기 루프 (가짜 브라우저) ─────────────────────────────


class FakePage:
    def __init__(self, url: str, html: str, closed: bool = False) -> None:
        self.url = url
        self.html = html
        self.closed = closed

    def is_closed(self) -> bool:
        return self.closed

    async def content(self) -> str:
        return self.html


class FakeContext:
    def __init__(self, pages: list[FakePage]) -> None:
        self.pages = pages


class FakeBrowser:
    def __init__(self, connected: bool = True) -> None:
        self.connected = connected

    def is_connected(self) -> bool:
        return self.connected


@pytest.fixture(autouse=True)
def _fast_poll(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(browser_login, "POLL_INTERVAL_S", 0.0)


async def _wait(browser: FakeBrowser, context: FakeContext, timeout_s: float = 0.05) -> str:
    return await browser_login._wait_for_login(browser, context, timeout_s)  # type: ignore[arg-type]  # pyright: ignore[reportPrivateUsage]


async def test_wait_for_login_ok_in_popup() -> None:
    context = FakeContext(
        [
            FakePage("https://sso.gachon.ac.kr/login", LOGIN_PAGE_HTML),
            FakePage(BASE + "/", LOGGED_IN_HTML),
        ]
    )
    assert await _wait(FakeBrowser(), context) == "ok"


async def test_wait_for_login_closed() -> None:
    assert await _wait(FakeBrowser(), FakeContext([])) == "closed"
    assert await _wait(FakeBrowser(), FakeContext([FakePage(BASE, "", closed=True)])) == "closed"
    page = FakePage(BASE + "/", LOGGED_IN_HTML)
    assert await _wait(FakeBrowser(connected=False), FakeContext([page])) == "closed"


async def test_wait_for_login_timeout() -> None:
    context = FakeContext([FakePage(BASE + "/login.php", LOGIN_PAGE_HTML)])
    assert await _wait(FakeBrowser(), context) == "timeout"


async def test_conftest_blocks_real_browser() -> None:
    """conftest 안전장치: interactive_login이 실제 브라우저를 띄우지 못한다."""
    with pytest.raises(RuntimeError, match="실제 브라우저"):
        await browser_login.interactive_login(timeout_s=0.01)
