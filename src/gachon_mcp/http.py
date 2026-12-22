"""사이버캠퍼스로 가는 모든 요청의 유일한 통로 (계약 파일).

- GET만 쓴다. 쓰기 요청을 보내는 공개 메서드는 만들지 않는다(AGENTS.md §3-2).
- 호스트 검사, 차단 경로 검사, 리다이렉트 직접 처리, 속도 제한, 세션 만료 감지를 여기서 한다.
- 쿠키 값과 전체 URL 쿼리(토큰이 들어 있을 수 있다)를 예외 메시지나 로그에 넣지 않는다.
"""

from __future__ import annotations

import asyncio
import logging
import posixpath
import re
import time
import weakref
from dataclasses import dataclass
from types import TracebackType
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

import httpx
from selectolax.lexbor import LexborHTMLParser

from gachon_mcp import config, privacy
from gachon_mcp.auth import store
from gachon_mcp.errors import (
    BlockedPathError,
    GachonError,
    NotLoggedInError,
    SessionExpiredError,
)
from gachon_mcp.parsers.identity import parse_own_name

_log = logging.getLogger(__name__)

SESSION_COOKIE_NAME = "MoodleSession"

# httpx·httpcore는 INFO 레벨에서 요청 URL 전체를 로그로 남긴다. MCP SDK가 루트 로거를 INFO로
# 설정하므로 그대로 두면 iCal authtoken, userid, 세션 관련 쿼리가 stderr(클라이언트 로그 파일)에
# 찍힌다. 이 모듈이 유일한 요청 통로이므로 여기서 두 로거를 WARNING으로 고정한다.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)
MAX_REDIRECTS = 5

_LOGIN_PATHS = frozenset({"/login/index.php", "/login.php"})

# 정확히 이 경로이거나(파일) 이 접두어로 시작하는(디렉터리, '/'로 끝남) 경로는 요청하지 않는다.
_BLOCKED_PATHS: tuple[str, ...] = (
    "/login/logout.php",  # 세션을 끊는다
    "/login/token.php",
    "/grade/report/grader/",
    "/user/index.php",  # 참여자 목록
    "/user/view.php",
    "/user/profile.php",
    "/user/edit.php",
    "/user/user_edit.php",
    "/user/managetoken.php",
    "/message/",
    "/local/ubmessage/",
    "/admin/",
    "/webservice/",
)
_BLOCKED_ACTIONS = frozenset({"grading", "downloadall", "grader"})


# ── 경로 정책 ──────────────────────────────────────────────


def _normalize_path(path: str) -> str:
    path = unquote(path) or "/"
    norm = posixpath.normpath(path)
    if norm.startswith("//"):  # normpath는 선두 '//'를 남긴다
        norm = "/" + norm.lstrip("/")
    if path.endswith("/") and not norm.endswith("/"):
        norm += "/"
    return norm


def check_path_allowed(url: str) -> None:
    """정책상 접근하지 않는 경로면 BlockedPathError를 낸다.

    경로는 정확히 일치하거나 디렉터리 접두어로 비교한다. 부분 문자열로 비교하지 않는다
    (`/grade/report/user/index.php`는 성적 페이지라서 허용해야 한다).
    """
    parts = urlsplit(url)
    path = _normalize_path(parts.path)
    for blocked in _BLOCKED_PATHS:
        if blocked.endswith("/"):
            if path.startswith(blocked) or path == blocked.rstrip("/"):
                raise BlockedPathError()
        elif path == blocked:
            raise BlockedPathError()
    actions = parse_qs(parts.query).get("action", [])
    if any(a.strip().lower() in _BLOCKED_ACTIONS for a in actions):
        raise BlockedPathError()


def _is_login_path(url: str) -> bool:
    return _normalize_path(urlsplit(url).path) in _LOGIN_PATHS


def _looks_like_login_page(html: str) -> bool:
    """로그인 폼만 있고 로그아웃 링크가 없으면 로그인 페이지로 본다."""
    if "login" not in html:
        return False
    tree = LexborHTMLParser(html)
    has_login_form = any(
        _normalize_path(urlsplit(node.attributes.get("action") or "").path).endswith(
            "/login/index.php"
        )
        for node in tree.css("form[action]")
    )
    if not has_login_form:
        return False
    has_logout = any(
        "/login/logout.php" in (node.attributes.get("href") or "") for node in tree.css("a[href]")
    )
    return not has_logout


# ── 속도 제한 ──────────────────────────────────────────────


class _RateLimiter:
    """이벤트 루프마다 하나. 동시성 1, 요청 시작 간격 ≥ min_interval."""

    def __init__(self) -> None:
        self.lock = asyncio.Lock()
        self.last_start: float | None = None

    async def wait(self, min_interval: float) -> None:
        """lock을 잡은 상태에서 호출한다."""
        if self.last_start is not None:
            delay = self.last_start + min_interval - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
        self.last_start = time.monotonic()


_limiters: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, _RateLimiter] = (
    weakref.WeakKeyDictionary()
)


def _limiter() -> _RateLimiter:
    loop = asyncio.get_running_loop()
    limiter = _limiters.get(loop)
    if limiter is None:
        limiter = _RateLimiter()
        _limiters[loop] = limiter
    return limiter


# ── 다운로드 ───────────────────────────────────────────────


@dataclass(frozen=True)
class Download:
    content: bytes
    content_type: str | None
    filename: str | None
    is_attachment: bool
    final_url: str


_CD_PARAM_RE = re.compile(r";\s*([!#$%&'*+.^_`|~0-9A-Za-z-]+)\s*=\s*(\"(?:[^\"\\]|\\.)*\"|[^;]*)")
_PCT_RE = re.compile(r"%[0-9A-Fa-f]{2}")


def _fix_mojibake(name: str) -> str:
    """UTF-8 바이트가 latin-1로 잘못 읽힌 경우 복원을 시도한다."""
    try:
        return name.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return name


def _decode_rfc5987(value: str) -> str | None:
    charset, sep, rest = value.partition("'")
    if not sep:
        return None
    _lang, sep, encoded = rest.partition("'")
    if not sep:
        return None
    try:
        return unquote(encoded, encoding=charset or "utf-8", errors="strict")
    except (LookupError, UnicodeDecodeError):
        return None


def parse_content_disposition(value: str | None) -> tuple[bool, str | None]:
    """Content-Disposition에서 (attachment 여부, 파일명)을 꺼낸다."""
    if not value:
        return False, None
    disposition = value.split(";", 1)[0].strip().lower()
    params: dict[str, str] = {}
    for m in _CD_PARAM_RE.finditer(value):
        raw = m.group(2).strip()
        if raw.startswith('"') and raw.endswith('"') and len(raw) >= 2:
            raw = re.sub(r"\\(.)", r"\1", raw[1:-1])
        params.setdefault(m.group(1).lower(), raw)

    filename: str | None = None
    if "filename*" in params:
        filename = _decode_rfc5987(params["filename*"])
    if not filename and params.get("filename"):
        filename = _fix_mojibake(params["filename"])
        if _PCT_RE.search(filename):
            filename = unquote(filename)
    if filename:
        filename = posixpath.basename(filename.replace("\\", "/")) or None
    return disposition == "attachment", filename


def _header_text(response: httpx.Response, name: str) -> str | None:
    """헤더를 원래 바이트에서 UTF-8 우선으로 읽는다."""
    raw = response.headers.get_list(name)
    if not raw:
        return None
    for key, val in response.headers.raw:
        if key.decode("latin-1").lower() == name.lower():
            try:
                return val.decode("utf-8")
            except UnicodeDecodeError:
                return val.decode("latin-1")
    return raw[0]


# ── 본인 이름 ─────────────────────────────────────────────


def _remember_own_name(html: str) -> None:
    """메모리에 본인 이름이 없으면 헤더에서 읽어 메모리와 키체인에 둔다.

    도구 출력의 본인 이름을 가리기 위해서다(privacy.scrub). 실패해도 요청은 계속한다.
    이름 값은 로그에 남기지 않는다.
    """
    try:
        if privacy.get_own_name() is not None:
            return
        name = parse_own_name(html)
        if name is None:
            return
        privacy.set_own_name(name)
        stored = privacy.get_own_name()
        if stored is not None and store.load_own_name() != stored:
            store.save_own_name(stored)
    except Exception:  # noqa: BLE001 - 가리기 준비가 요청을 깨뜨리면 안 된다
        _log.warning("본인 이름을 읽거나 저장하지 못했습니다.")


# ── 클라이언트 ─────────────────────────────────────────────


class CyberCampusClient:
    """세션 쿠키로 사이버캠퍼스 페이지를 GET하는 비동기 클라이언트.

    사용법::

        async with CyberCampusClient() as c:
            html = await c.get_html("/course/view.php", {"id": 123})
    """

    def __init__(
        self,
        session_cookie: str | None = None,
        *,
        base_url: str = config.BASE_URL,
        min_interval: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        cookie = session_cookie if session_cookie is not None else store.load_session()
        if not cookie:
            raise NotLoggedInError()
        base = urlsplit(base_url)
        self._base_url = base_url.rstrip("/")
        self._scheme = base.scheme
        self._host = (base.hostname or "").lower()
        self._min_interval = config.MIN_INTERVAL_S if min_interval is None else min_interval
        self._last_url = self._base_url + "/"
        self._client = httpx.AsyncClient(
            headers={
                "User-Agent": config.USER_AGENT,
                "Cookie": f"{SESSION_COOKIE_NAME}={cookie}",
            },
            timeout=config.TIMEOUT_S,
            follow_redirects=False,
            transport=transport,
        )

    async def __aenter__(self) -> CyberCampusClient:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        await self.aclose()

    async def aclose(self) -> None:
        await self._client.aclose()

    @property
    def last_url(self) -> str:
        """마지막 요청이 최종적으로 도착한 URL(리다이렉트 반영). 로그에 남기지 않는다."""
        return self._last_url

    # 내부 ------------------------------------------------------------

    def _resolve(self, path_or_url: str, params: dict[str, str | int] | None = None) -> str:
        url = urljoin(self._base_url + "/", path_or_url)
        if params:
            url = str(httpx.URL(url).copy_merge_params({k: str(v) for k, v in params.items()}))
        self._check_url(url)
        return url

    def _check_url(self, url: str) -> None:
        parts = urlsplit(url)
        if parts.scheme != self._scheme or (parts.hostname or "").lower() != self._host:
            raise BlockedPathError("사이버캠퍼스가 아닌 주소에는 접근하지 않습니다.")
        check_path_allowed(url)

    async def _send(self, url: str, *, stream: bool) -> httpx.Response:
        """리다이렉트를 직접 따라가며 최종 응답을 돌려준다. 호출자는 limiter lock을 잡고 있다."""
        limiter = _limiter()
        for _ in range(MAX_REDIRECTS + 1):
            await limiter.wait(self._min_interval)
            request = self._client.build_request("GET", url)
            try:
                response = await self._client.send(request, stream=stream)
            except httpx.TimeoutException:
                raise GachonError("사이버캠퍼스 응답 시간이 초과되었습니다.") from None
            except httpx.HTTPError:
                raise GachonError("사이버캠퍼스에 연결하지 못했습니다.") from None

            if not response.is_redirect:
                self._last_url = url
                return response

            location = response.headers.get("location")
            await response.aclose()
            if not location:
                raise GachonError("사이버캠퍼스가 잘못된 리다이렉트를 돌려주었습니다.")
            target = urljoin(url, location)
            if _is_login_path(target):
                raise SessionExpiredError()
            self._check_url(target)
            url = target
        raise GachonError("리다이렉트가 너무 많습니다.")

    @staticmethod
    def _raise_for_status(response: httpx.Response) -> None:
        status = response.status_code
        if status < 400:
            return
        if status in (401, 403):
            raise GachonError("이 페이지에 접근할 권한이 없습니다.")
        if status == 404:
            raise GachonError("페이지를 찾을 수 없습니다.")
        raise GachonError(f"사이버캠퍼스가 오류를 돌려주었습니다 (HTTP {status}).")

    # 공개 API ----------------------------------------------------------

    async def get_html(self, path_or_url: str, params: dict[str, str | int] | None = None) -> str:
        url = self._resolve(path_or_url, params)
        limiter = _limiter()
        async with limiter.lock:
            response = await self._send(url, stream=False)
        self._raise_for_status(response)
        html = response.text
        if _looks_like_login_page(html):
            raise SessionExpiredError()
        _remember_own_name(html)
        return html

    async def get_download(
        self, path_or_url: str, params: dict[str, str | int] | None = None
    ) -> Download:
        """파일을 스트리밍으로 받는다. MAX_DOWNLOAD_BYTES를 넘으면 GachonError."""
        url = self._resolve(path_or_url, params)
        limit = config.MAX_DOWNLOAD_BYTES
        too_big = GachonError(f"파일이 너무 큽니다 (최대 {limit // (1024 * 1024)}MB).")
        limiter = _limiter()
        async with limiter.lock:
            response = await self._send(url, stream=True)
            try:
                self._raise_for_status(response)
                declared = response.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > limit:
                    raise too_big
                chunks: list[bytes] = []
                size = 0
                try:
                    async for chunk in response.aiter_bytes():
                        size += len(chunk)
                        if size > limit:
                            raise too_big
                        chunks.append(chunk)
                except httpx.HTTPError:
                    raise GachonError("파일을 받는 중 연결이 끊겼습니다.") from None
            finally:
                await response.aclose()

        content_type = response.headers.get("content-type")
        if content_type and content_type.split(";")[0].strip().lower() == "text/html":
            body = b"".join(chunks).decode(response.encoding or "utf-8", errors="replace")
            if _looks_like_login_page(body):
                raise SessionExpiredError()
        is_attachment, filename = parse_content_disposition(
            _header_text(response, "content-disposition")
        )
        return Download(
            content=b"".join(chunks),
            content_type=content_type,
            filename=filename,
            is_attachment=is_attachment,
            final_url=self._last_url,
        )


async def fetch_ical(url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> str:
    """쿠키 없이 iCal 내보내기 URL을 GET한다. URL에 비밀 토큰이 있으므로 어디에도 남기지 않는다."""
    parts = urlsplit(url)
    if parts.scheme != "https" or (parts.hostname or "").lower() != config.HOST:
        raise BlockedPathError("사이버캠퍼스가 아닌 주소에는 접근하지 않습니다.")
    check_path_allowed(url)
    invalid = GachonError("iCal 내보내기 URL이 올바르지 않거나 만료되었습니다.")
    limiter = _limiter()
    async with (
        httpx.AsyncClient(
            headers={"User-Agent": config.USER_AGENT},
            timeout=config.TIMEOUT_S,
            follow_redirects=False,
            transport=transport,
        ) as client,
        limiter.lock,
    ):
        await limiter.wait(config.MIN_INTERVAL_S)
        try:
            response = await client.get(url)
        except httpx.TimeoutException:
            raise GachonError("사이버캠퍼스 응답 시간이 초과되었습니다.") from None
        except httpx.HTTPError:
            raise GachonError("사이버캠퍼스에 연결하지 못했습니다.") from None
    if response.is_redirect or response.status_code >= 400:
        raise invalid
    body = response.text
    if "BEGIN:VCALENDAR" not in body:
        raise invalid
    return body
