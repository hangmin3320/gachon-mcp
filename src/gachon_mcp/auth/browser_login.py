"""브라우저 로그인 (담당: B1 auth 워커).

사용자가 Playwright로 연 브라우저에서 직접 로그인하면 `MoodleSession` 쿠키를 받아
`store.save_session()`으로 키체인에 저장한다. 비밀번호는 받지 않는다.

- 입력란에 값을 넣거나 비밀번호를 다루는 코드는 없다. 사용자가 화면에서 직접 로그인한다.
- 쿠키 값, URL 토큰, 사용자 이름은 로그나 메시지에 넣지 않는다.
- Playwright 부분은 얇게 두고, 판정 로직은 순수 함수로 빼서 단위 테스트한다.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit

from pydantic import BaseModel
from selectolax.lexbor import LexborHTMLParser

from gachon_mcp import config
from gachon_mcp.auth import store

if TYPE_CHECKING:
    from playwright.async_api import Browser, BrowserContext, Playwright

SESSION_COOKIE_NAME = "MoodleSession"
LOGIN_URL = config.BASE_URL + "/login.php"
UPCOMING_URL = config.BASE_URL + "/calendar/view.php?view=upcoming"
ICAL_EXPORT_PATH = "/calendar/export_execute.php"
ICAL_PRESET_TIME = "recentupcoming"

LOGOUT_LINK_SELECTOR = 'a[href*="/login/logout.php"]'
ICAL_LINK_SELECTOR = 'a[href*="/calendar/export_execute.php"]'

BROWSER_CHANNELS: tuple[str | None, ...] = ("chrome", "msedge", None)  # None = 번들 Chromium
POLL_INTERVAL_S = 1.0
NAV_TIMEOUT_MS = 30_000

INSTALL_HINT = (
    "로그인에 쓸 브라우저를 찾지 못했습니다. Chrome이나 Edge를 설치하거나 "
    "터미널에서 `uvx playwright install chromium`(소스에서 실행 중이면 "
    "`uv run playwright install chromium`)을 실행한 뒤 다시 시도하세요."
)


class LoginResult(BaseModel):
    ok: bool
    ical_saved: bool
    message: str


# ── 순수 함수 (단위 테스트 대상) ──────────────────────────────


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower()


def extract_session_cookie(cookies: Iterable[Mapping[str, Any]]) -> str | None:
    """쿠키 목록에서 사이버캠퍼스의 `MoodleSession` 값을 꺼낸다. 없으면 None."""
    for cookie in cookies:
        if cookie.get("name") != SESSION_COOKIE_NAME:
            continue
        domain = str(cookie.get("domain") or "").lower().lstrip(".")
        if domain != config.HOST:
            continue
        value = cookie.get("value")
        if isinstance(value, str) and value:
            return value
    return None


def is_login_complete(url: str, html: str) -> bool:
    """사이버캠퍼스 페이지에 로그아웃 링크가 보이면 로그인을 마친 것으로 본다."""
    if _host(url) != config.HOST:
        return False
    if "/login/logout.php" not in html:
        return False
    return LexborHTMLParser(html).css_first(LOGOUT_LINK_SELECTOR) is not None


def normalize_ical_url(href: str) -> str | None:
    """iCal 내보내기 링크를 절대 URL로 바꾸고 `preset_time`을 `recentupcoming`으로 맞춘다.

    사이버캠퍼스의 `/calendar/export_execute.php`가 아니거나 `authtoken`이 없으면 None.
    """
    url = urljoin(config.BASE_URL + "/", href.strip())
    parts = urlsplit(url)
    if parts.scheme != "https" or _host(url) != config.HOST or parts.path != ICAL_EXPORT_PATH:
        return None
    query = parse_qsl(parts.query, keep_blank_values=True)
    if not any(k == "authtoken" and v for k, v in query):
        return None
    rewritten = [(k, v) for k, v in query if k != "preset_time"]
    rewritten.append(("preset_time", ICAL_PRESET_TIME))
    return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(rewritten), ""))


def find_ical_url(html: str) -> str | None:
    """예정된 일정 페이지 HTML에서 iCal 내보내기 URL을 찾아 정규화한다."""
    for node in LexborHTMLParser(html).css(ICAL_LINK_SELECTOR):
        href = node.attributes.get("href")
        if href:
            url = normalize_ical_url(href)
            if url:
                return url
    return None


# ── Playwright ───────────────────────────────────────────────


async def _launch_browser(pw: Playwright) -> Browser | None:
    """Chrome → Edge → 번들 Chromium 순서로 화면에 보이는 브라우저를 띄운다."""
    from playwright.async_api import Error as PlaywrightError

    for channel in BROWSER_CHANNELS:
        try:
            if channel is None:
                return await pw.chromium.launch(headless=False)
            return await pw.chromium.launch(channel=channel, headless=False)
        except PlaywrightError:
            continue
    return None


async def _wait_for_login(browser: Browser, context: BrowserContext, timeout_s: float) -> str:
    """로그인 완료를 기다린다. 'ok', 'closed', 'timeout' 중 하나를 돌려준다."""
    from playwright.async_api import Error as PlaywrightError

    deadline = time.monotonic() + timeout_s
    while True:
        if not browser.is_connected():
            return "closed"
        pages = [p for p in context.pages if not p.is_closed()]
        if not pages:
            return "closed"
        for page in pages:  # SSO가 새 탭이나 팝업을 열 수 있다
            try:
                if is_login_complete(page.url, await page.content()):
                    return "ok"
            except PlaywrightError:
                continue  # 이동 중이거나 닫히는 중
        if time.monotonic() >= deadline:
            return "timeout"
        await asyncio.sleep(POLL_INTERVAL_S)


async def _save_ical(context: BrowserContext) -> bool:
    """같은 컨텍스트에서 예정된 일정 페이지를 열어 iCal URL을 저장한다."""
    from playwright.async_api import Error as PlaywrightError

    try:
        page = await context.new_page()
        await page.goto(UPCOMING_URL, timeout=NAV_TIMEOUT_MS)
        html = await page.content()
    except PlaywrightError:
        return False
    url = find_ical_url(html)
    if not url:
        return False
    store.save_ical_url(url)
    return True


async def interactive_login(timeout_s: float = 300) -> LoginResult:
    """브라우저를 띄워 사용자가 직접 통합 로그인(SSO)을 하게 하고 세션을 키체인에 저장한다."""
    try:
        from playwright.async_api import Error as PlaywrightError
        from playwright.async_api import async_playwright
    except ImportError:
        return LoginResult(ok=False, ical_saved=False, message=INSTALL_HINT)

    async with async_playwright() as pw:
        browser = await _launch_browser(pw)
        if browser is None:
            return LoginResult(ok=False, ical_saved=False, message=INSTALL_HINT)
        context: BrowserContext | None = None
        try:
            context = await browser.new_context()  # 임시 프로필(비영속)
            page = await context.new_page()
            # 첫 이동이 실패해도 창이 열려 있으면 사용자가 직접 다시 시도할 수 있다
            with contextlib.suppress(PlaywrightError):
                await page.goto(LOGIN_URL, timeout=NAV_TIMEOUT_MS)

            outcome = await _wait_for_login(browser, context, timeout_s)
            if outcome == "closed":
                return LoginResult(
                    ok=False,
                    ical_saved=False,
                    message="로그인을 마치기 전에 브라우저 창이 닫혔습니다. 다시 시도하세요.",
                )
            if outcome == "timeout":
                return LoginResult(
                    ok=False,
                    ical_saved=False,
                    message=f"{int(timeout_s)}초 안에 로그인을 마치지 못했습니다. 다시 시도하세요.",
                )

            cookie = extract_session_cookie(await context.cookies(config.BASE_URL))
            if not cookie:
                return LoginResult(
                    ok=False,
                    ical_saved=False,
                    message="로그인은 확인했지만 세션 쿠키를 찾지 못했습니다. 다시 시도하세요.",
                )
            store.save_session(cookie)

            ical_saved = await _save_ical(context)
            message = "로그인했습니다. 세션을 키체인에 저장했습니다."
            if ical_saved:
                message += " 일정(iCal) 내보내기 URL도 저장했습니다."
            else:
                message += " 일정(iCal) 내보내기 URL은 찾지 못했습니다."
            return LoginResult(ok=True, ical_saved=ical_saved, message=message)
        except PlaywrightError:
            return LoginResult(
                ok=False,
                ical_saved=False,
                message="브라우저를 제어하는 중 오류가 발생했습니다. 다시 시도하세요.",
            )
        finally:
            if context is not None:
                with contextlib.suppress(PlaywrightError):
                    await context.close()
            with contextlib.suppress(PlaywrightError):
                await browser.close()
