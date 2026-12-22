"""사이버캠퍼스로 가는 모든 요청의 유일한 통로 (계약 파일).

- 페이지는 GET으로만 받는다. 예외는 학교 뷰어와 같은 다운로드 허용 상태 조회 POST 한 건
  (`ubfile_download_allowed`, ADR 0003)뿐이다. 임의 URL·본문으로 POST하는 메서드는 만들지 않는다.
- 호스트·포트 검사, 허용 경로 검사(허용 목록 + 차단 목록), 리다이렉트 직접 처리, 응답 크기와
  전체 시간 상한, 속도 제한, 세션 만료 감지를 여기서 한다.
- 쿠키 값과 전체 URL 쿼리(토큰이 들어 있을 수 있다)를 예외 메시지나 로그에 넣지 않는다.
"""

from __future__ import annotations

import asyncio
import json
import logging
import posixpath
import re
import time
import weakref
from collections.abc import Callable
from dataclasses import dataclass
from types import TracebackType
from urllib.parse import parse_qs, unquote, urljoin, urlsplit

import httpx
from selectolax.lexbor import LexborHTMLParser

from gachon_mcp import config
from gachon_mcp.auth import store
from gachon_mcp.errors import (
    BlockedPathError,
    GachonError,
    NotLoggedInError,
    SessionExpiredError,
)

SESSION_COOKIE_NAME = "MoodleSession"

# httpx·httpcore는 INFO 레벨에서 요청 URL 전체를 로그로 남긴다. MCP SDK가 루트 로거를 INFO로
# 설정하므로 그대로 두면 iCal authtoken, userid, 세션 관련 쿼리가 stderr(클라이언트 로그 파일)에
# 찍힌다. 이 모듈이 유일한 요청 통로이므로 여기서 두 로거를 WARNING으로 고정한다.
for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).setLevel(logging.WARNING)
MAX_REDIRECTS = 5
MAX_HTML_BYTES = 5 * 1024 * 1024  # get_html, fetch_ical 응답 상한(리뷰 L3)
MAX_STATE_BYTES = 64 * 1024  # 뷰어 상태 조회 응답 상한
TOTAL_TIMEOUT_S = 60.0  # 페이지 요청 한 건의 전체 시간(리다이렉트 포함)
DOWNLOAD_TOTAL_TIMEOUT_S = 300.0  # 파일 다운로드 한 건의 전체 시간


class ResponseTooLargeError(GachonError):
    default_message = "사이버캠퍼스 응답이 너무 큽니다."


_LOGIN_PATHS = frozenset({"/login/index.php", "/login.php"})

# 도구가 실제로 요청하거나 서버가 리다이렉트로 보내는 경로만 허용한다(리뷰 M2).
# 새 도구가 다른 경로를 써야 하면 여기에 추가한다. 막히면 "열리지 않음"으로 안전하게 실패한다.
_ALLOWED_PATHS = frozenset(
    {
        "/",
        "/local/ubion/user/",  # 나의 강좌
        "/course/view.php",
        "/calendar/view.php",
        "/mod/ubboard/my.php",
        "/mod/ubboard/article.php",
        "/mod/assign/view.php",
        "/mod/quiz/index.php",
        "/mod/folder/view.php",
        "/mod/ubfile/view.php",
        "/local/ubdoc/download.php",
        "/report/ubcompletion/progress.php",
        "/report/ubcompletion/user_progress_a.php",  # progress.php가 303으로 보내는 곳
        "/grade/report/user/index.php",  # 본인 성적
    }
)
# 접두어로 허용한다. 세부 검사(컴포넌트 제한)는 materials.fetch.check_material_url이 한다.
_ALLOWED_PREFIXES: tuple[str, ...] = ("/pluginfile.php/",)

ICAL_EXPORT_PATH = "/calendar/export_execute.php"  # fetch_ical만 쓴다
UBDOC_WORKER_PATH = "/local/ubdoc/worker.php"  # ubfile_download_allowed만 쓴다(POST)

_ALLOWED_ACTIONS = frozenset({"", "view"})
# 다른 사용자를 가리킬 수 있는 쿼리 키. iCal 내보내기의 userid만 예외다.
_USER_PARAMS = frozenset({"userid", "user", "sid", "rownum"})

# 두 번째 방어선. 정확히 이 경로이거나(파일) 이 접두어로 시작하는(디렉터리, '/'로 끝남) 경로.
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


# ── 경로 정책 ──────────────────────────────────────────────


def _normalize_path(path: str) -> str:
    path = unquote(path) or "/"
    norm = posixpath.normpath(path)
    if norm.startswith("//"):  # normpath는 선두 '//'를 남긴다
        norm = "/" + norm.lstrip("/")
    if path.endswith("/") and not norm.endswith("/"):
        norm += "/"
    return norm


def _strip_path_info(path: str) -> str:
    """`/x.php/extra`의 PATH_INFO(`/extra`)를 잘라 낸다. Apache AcceptPathInfo 대비(리뷰 L1)."""
    idx = path.lower().find(".php/")
    return path[: idx + 4] if idx != -1 else path


def _letters(value: str) -> str:
    """영문자만 남긴다. Moodle PARAM_ALPHA처럼 `grad-ing`을 `grading`으로 본다."""
    return re.sub(r"[^a-z]", "", value.lower())


def _check_origin(url: str, scheme: str, host: str) -> None:
    """스킴, 호스트, 포트(없거나 443)가 사이버캠퍼스인지 본다(리뷰 L5)."""
    parts = urlsplit(url)
    try:
        port = parts.port
    except ValueError:
        port = -1
    if parts.scheme != scheme or (parts.hostname or "").lower() != host or port not in (None, 443):
        raise BlockedPathError("사이버캠퍼스가 아닌 주소에는 접근하지 않습니다.")


def _check_path(
    url: str,
    *,
    paths: frozenset[str],
    prefixes: tuple[str, ...] = (),
    user_param_exempt: frozenset[str] = frozenset(),
) -> None:
    parts = urlsplit(url)
    full = _normalize_path(parts.path)
    path = _strip_path_info(full)
    if not any(full.startswith(p) for p in prefixes) and path not in paths:
        raise BlockedPathError()
    for blocked in _BLOCKED_PATHS:
        if blocked.endswith("/"):
            if path.startswith(blocked) or path == blocked.rstrip("/"):
                raise BlockedPathError()
        elif path == blocked:
            raise BlockedPathError()
    query = parse_qs(parts.query, keep_blank_values=True)
    for key, values in query.items():
        name = _letters(key)
        if name == "action" and any(_letters(v) not in _ALLOWED_ACTIONS for v in values):
            raise BlockedPathError()
        if name in _USER_PARAMS and name not in user_param_exempt:
            raise BlockedPathError()


def check_path_allowed(url: str) -> None:
    """정책상 접근하지 않는 경로면 BlockedPathError를 낸다.

    허용 목록(`_ALLOWED_PATHS`, `_ALLOWED_PREFIXES`)에 있는 경로만 통과한다. 경로는 정확히
    일치로 비교하고(PATH_INFO는 잘라 낸다), 차단 목록을 한 번 더 본다. `action`은 비어 있거나
    `view`만, 다른 사용자를 가리키는 쿼리 키(`userid`, `user`, `sid`, `rownum`)는 거부한다.
    """
    _check_path(url, paths=_ALLOWED_PATHS, prefixes=_ALLOWED_PREFIXES)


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


# ── 응답 읽기 ─────────────────────────────────────────────


async def _read_capped(response: httpx.Response, limit: int, too_big: GachonError) -> bytes:
    """스트리밍 응답을 limit 바이트까지만 읽는다. 넘으면 too_big을 낸다. 응답을 닫지는 않는다."""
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
        raise GachonError("응답을 받는 중 연결이 끊겼습니다.") from None
    return b"".join(chunks)


def _decode(response: httpx.Response, body: bytes) -> str:
    return body.decode(response.encoding or "utf-8", errors="replace")


def _html_too_big() -> ResponseTooLargeError:
    return ResponseTooLargeError(
        f"사이버캠퍼스 응답이 너무 큽니다 (최대 {MAX_HTML_BYTES // (1024 * 1024)}MB)."
    )


_TIMED_OUT = "사이버캠퍼스 응답 시간이 초과되었습니다."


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
        _check_origin(url, self._scheme, self._host)
        check_path_allowed(url)

    async def _send_once(self, request: httpx.Request, *, stream: bool) -> httpx.Response:
        """요청 한 건을 보낸다. 호출자는 limiter lock을 잡고 있다."""
        await _limiter().wait(self._min_interval)
        try:
            return await self._client.send(request, stream=stream)
        except httpx.TimeoutException:
            raise GachonError(_TIMED_OUT) from None
        except httpx.HTTPError:
            raise GachonError("사이버캠퍼스에 연결하지 못했습니다.") from None

    async def _send(
        self,
        url: str,
        *,
        stream: bool,
        check: Callable[[str], object] | None = None,
    ) -> httpx.Response:
        """리다이렉트를 직접 따라가며 최종 응답을 돌려준다. 호출자는 limiter lock을 잡고 있다.

        check가 있으면 리다이렉트 대상마다 기본 검사에 더해 호출한다(리뷰 L2).
        """
        for _ in range(MAX_REDIRECTS + 1):
            response = await self._send_once(self._client.build_request("GET", url), stream=stream)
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
            if check is not None:
                check(target)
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
        """페이지를 받는다. MAX_HTML_BYTES를 넘거나 TOTAL_TIMEOUT_S를 넘기면 GachonError."""
        url = self._resolve(path_or_url, params)
        limiter = _limiter()
        async with limiter.lock:
            try:
                async with asyncio.timeout(TOTAL_TIMEOUT_S):
                    response = await self._send(url, stream=True)
                    try:
                        self._raise_for_status(response)
                        body = await _read_capped(response, MAX_HTML_BYTES, _html_too_big())
                    finally:
                        await response.aclose()
            except TimeoutError:
                raise GachonError(_TIMED_OUT) from None
        html = _decode(response, body)
        if _looks_like_login_page(html):
            raise SessionExpiredError()
        return html

    async def get_download(
        self,
        path_or_url: str,
        params: dict[str, str | int] | None = None,
        *,
        check: Callable[[str], object] | None = None,
    ) -> Download:
        """파일을 스트리밍으로 받는다. MAX_DOWNLOAD_BYTES를 넘으면 GachonError.

        check는 리다이렉트 대상마다 추가로 호출할 검사 함수다. 허용하지 않으면 예외를 내야 한다.
        """
        url = self._resolve(path_or_url, params)
        limit = config.MAX_DOWNLOAD_BYTES
        too_big = ResponseTooLargeError(f"파일이 너무 큽니다 (최대 {limit // (1024 * 1024)}MB).")
        limiter = _limiter()
        async with limiter.lock:
            try:
                async with asyncio.timeout(DOWNLOAD_TOTAL_TIMEOUT_S):
                    response = await self._send(url, stream=True, check=check)
                    try:
                        self._raise_for_status(response)
                        content = await _read_capped(response, limit, too_big)
                    finally:
                        await response.aclose()
            except TimeoutError:
                raise GachonError(_TIMED_OUT) from None

        content_type = response.headers.get("content-type")
        is_html = bool(content_type) and content_type.split(";")[0].strip().lower() == "text/html"
        if is_html and _looks_like_login_page(_decode(response, content)):
            raise SessionExpiredError()
        is_attachment, filename = parse_content_disposition(
            _header_text(response, "content-disposition")
        )
        return Download(
            content=content,
            content_type=content_type,
            filename=filename,
            is_attachment=is_attachment,
            final_url=self._last_url,
        )

    async def ubfile_download_allowed(self, cmid: int) -> bool:
        """학교 뷰어가 이 강의자료(ubfile)의 다운로드를 허용했는지 묻는다 (ADR 0003).

        뷰어가 자료를 열 때 보내는 상태 조회 POST 한 건을 그대로 보낸다. 경로, `job`, 필드는
        고정이다. 응답에서 `state_code`와 `file_download`만 읽고, `state_code == "100"`이고
        `file_download == "1"`일 때만 True다. 그 밖의 필드(`file_url` 등)는 읽지 않는다.
        리다이렉트는 따라가지 않는다(로그인 페이지면 SessionExpiredError, 그 밖은 False).
        """
        if isinstance(cmid, bool) or not isinstance(cmid, int) or cmid <= 0:
            return False
        url = self._base_url + UBDOC_WORKER_PATH
        _check_origin(url, self._scheme, self._host)
        _check_path(url, paths=frozenset({UBDOC_WORKER_PATH}))
        request = self._client.build_request(
            "POST",
            url,
            data={
                "job": "checkState",
                "id": str(cmid),
                "tp": "m",
                "pg": "ubfile",
                "item": "",
                "fid": "",
            },
            headers={
                "X-Requested-With": "XMLHttpRequest",
                "Referer": f"{self._base_url}/local/ubdoc/?id={cmid}&tp=m&pg=ubfile",
            },
        )
        too_big = ResponseTooLargeError()
        limiter = _limiter()
        async with limiter.lock:
            try:
                async with asyncio.timeout(TOTAL_TIMEOUT_S):
                    response = await self._send_once(request, stream=True)
                    try:
                        if response.is_redirect:
                            target = urljoin(url, response.headers.get("location") or "")
                            if _is_login_path(target):
                                raise SessionExpiredError()
                            return False
                        self._raise_for_status(response)
                        body = await _read_capped(response, MAX_STATE_BYTES, too_big)
                    finally:
                        await response.aclose()
            except TimeoutError:
                raise GachonError(_TIMED_OUT) from None
        text = _decode(response, body)
        try:
            data = json.loads(text)
        except ValueError:
            if _looks_like_login_page(text):
                raise SessionExpiredError() from None
            return False
        if not isinstance(data, dict):
            return False
        state_code = data.get("state_code")
        file_download = data.get("file_download")
        return (
            isinstance(state_code, str | int)
            and str(state_code) == "100"
            and isinstance(file_download, str | int)
            and str(file_download) == "1"
        )


async def fetch_ical(url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> str:
    """쿠키 없이 iCal 내보내기 URL을 GET한다. URL에 비밀 토큰이 있으므로 어디에도 남기지 않는다."""
    _check_origin(url, "https", config.HOST)
    # 내보내기 URL에는 본인 userid가 정상적으로 들어 있다. 이 경로에서만 userid를 허용한다.
    _check_path(url, paths=frozenset({ICAL_EXPORT_PATH}), user_param_exempt=frozenset({"userid"}))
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
        try:
            async with asyncio.timeout(TOTAL_TIMEOUT_S):
                await limiter.wait(config.MIN_INTERVAL_S)
                try:
                    response = await client.send(client.build_request("GET", url), stream=True)
                except httpx.TimeoutException:
                    raise GachonError(_TIMED_OUT) from None
                except httpx.HTTPError:
                    raise GachonError("사이버캠퍼스에 연결하지 못했습니다.") from None
                try:
                    if response.is_redirect or response.status_code >= 400:
                        raise invalid
                    body = _decode(
                        response, await _read_capped(response, MAX_HTML_BYTES, _html_too_big())
                    )
                finally:
                    await response.aclose()
        except TimeoutError:
            raise GachonError(_TIMED_OUT) from None
    if "BEGIN:VCALENDAR" not in body:
        raise invalid
    return body
