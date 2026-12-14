from __future__ import annotations

import logging
import time

import httpx
import pytest
import respx

from gachon_mcp import config
from gachon_mcp.auth import store
from gachon_mcp.errors import (
    BlockedPathError,
    GachonError,
    NotLoggedInError,
    SessionExpiredError,
)
from gachon_mcp.http import (
    CyberCampusClient,
    check_path_allowed,
    fetch_ical,
    parse_content_disposition,
)

BASE = config.BASE_URL
COOKIE = "test-cookie"
LOGGED_IN_HTML = '<html><body><a href="/login/logout.php?sesskey=x">로그아웃</a>ok</body></html>'
LOGIN_FORM_HTML = (
    '<html><body><form action="https://cyber.gachon.ac.kr/login/index.php" method="post">'
    '<input name="username"></form></body></html>'
)


def make_client(**kw) -> CyberCampusClient:
    kw.setdefault("min_interval", 0)
    return CyberCampusClient(COOKIE, **kw)


# ── 차단 경로 ─────────────────────────────────────────────


@pytest.mark.parametrize(
    "path",
    [
        "/login/logout.php?sesskey=abc",
        "/mod/assign/view.php?id=1&action=grading",
        "/mod/assign/view.php?id=1&action=downloadall",
        "/mod/assign/view.php?id=1&action=grader",
        "/grade/report/grader/index.php?id=1",
        "/user/index.php?id=1",
        "/user/view.php?id=1&course=1",
        "/user/profile.php?id=1",
        "/message/index.php",
        "/local/ubmessage/",
        "/local/ubmessage/index.php",
        "/user/edit.php",
        "/user/user_edit.php",
        "/user/managetoken.php",
        "/admin/",
        "/admin/settings.php",
        "/login/token.php",
        "/webservice/rest/server.php",
        # 우회 시도
        "/course/../user/index.php?id=1",
        "//user/index.php",
        "/%75ser/index.php",
        "/mod/assign/view.php?id=1&action=GRADING",
    ],
)
def test_blocked_paths(path: str) -> None:
    with pytest.raises(BlockedPathError):
        check_path_allowed(BASE + path)


@pytest.mark.parametrize(
    "path",
    [
        "/course/view.php?id=1",
        "/mod/ubboard/my.php",
        "/local/ubdoc/download.php?id=1&tp=m&pg=ubfile",
        "/pluginfile.php/1/mod_folder/content/0/a.pdf?forcedownload=1",
        "/grade/report/user/index.php?id=1",  # 본인 성적
        "/local/ubion/user/",  # 나의 강좌
        "/mod/assign/view.php?id=1",
        "/mod/assign/view.php?id=1&action=view",
        "/report/ubcompletion/progress.php?id=1",
    ],
)
def test_allowed_paths(path: str) -> None:
    check_path_allowed(BASE + path)


# ── 생성 ──────────────────────────────────────────────────


def test_no_session_raises_not_logged_in() -> None:
    with pytest.raises(NotLoggedInError):
        CyberCampusClient()


async def test_session_loaded_from_store(respx_mock: respx.MockRouter) -> None:
    store.save_session(COOKIE)
    route = respx_mock.get("/course/view.php").respond(200, html=LOGGED_IN_HTML)
    async with CyberCampusClient(min_interval=0) as c:
        await c.get_html("/course/view.php", {"id": 3})
    request = route.calls.last.request
    assert request.headers["cookie"] == f"MoodleSession={COOKIE}"
    assert request.headers["user-agent"] == config.USER_AGENT
    assert request.url.params["id"] == "3"


# ── 세션 만료 감지 ───────────────────────────────────────────


@pytest.mark.parametrize("target", ["/login/index.php", "https://cyber.gachon.ac.kr/login.php"])
async def test_redirect_to_login_is_session_expired(
    respx_mock: respx.MockRouter, target: str
) -> None:
    respx_mock.get("/course/view.php").respond(303, headers={"Location": target})
    async with make_client() as c:
        with pytest.raises(SessionExpiredError):
            await c.get_html("/course/view.php?id=1")


async def test_login_form_html_is_session_expired(respx_mock: respx.MockRouter) -> None:
    respx_mock.get("/").respond(200, html=LOGIN_FORM_HTML)
    async with make_client() as c:
        with pytest.raises(SessionExpiredError):
            await c.get_html("/")


async def test_login_form_with_logout_link_is_ok(respx_mock: respx.MockRouter) -> None:
    html = LOGIN_FORM_HTML.replace("</body>", '<a href="/login/logout.php">x</a></body>')
    respx_mock.get("/").respond(200, html=html)
    async with make_client() as c:
        assert "username" in await c.get_html("/")


# ── 리다이렉트 ─────────────────────────────────────────────


async def test_same_host_redirect_followed(respx_mock: respx.MockRouter) -> None:
    respx_mock.get("/mod/ubfile/viewer.php").respond(
        302, headers={"Location": "/local/ubdoc/?id=1&tp=m&pg=ubfile"}
    )
    respx_mock.get("/local/ubdoc/").respond(200, html=LOGGED_IN_HTML)
    async with make_client() as c:
        html = await c.get_html("/mod/ubfile/viewer.php", {"id": 1})
        assert "ok" in html
        assert c.last_url.startswith(BASE + "/local/ubdoc/")


async def test_other_host_redirect_blocked(respx_mock: respx.MockRouter) -> None:
    respx_mock.get("/course/view.php").respond(
        302, headers={"Location": "https://evil.example.com/x"}
    )
    async with make_client() as c:
        with pytest.raises(BlockedPathError):
            await c.get_html("/course/view.php?id=1")


async def test_redirect_to_blocked_path_blocked(respx_mock: respx.MockRouter) -> None:
    respx_mock.get("/course/view.php").respond(302, headers={"Location": "/login/logout.php"})
    async with make_client() as c:
        with pytest.raises(BlockedPathError):
            await c.get_html("/course/view.php?id=1")


async def test_too_many_redirects(respx_mock: respx.MockRouter) -> None:
    respx_mock.get("/loop.php").respond(302, headers={"Location": "/loop.php"})
    async with make_client() as c:
        with pytest.raises(GachonError):
            await c.get_html("/loop.php")


async def test_absolute_url_other_host_blocked(respx_mock: respx.MockRouter) -> None:
    async with make_client() as c:
        with pytest.raises(BlockedPathError):
            await c.get_html("https://example.com/course/view.php")
        with pytest.raises(BlockedPathError):
            await c.get_html("http://cyber.gachon.ac.kr/course/view.php")
        with pytest.raises(BlockedPathError):
            await c.get_html("/user/index.php", {"id": 1})


async def test_http_error_message_has_no_url(respx_mock: respx.MockRouter) -> None:
    respx_mock.get("/course/view.php").respond(500)
    async with make_client() as c:
        with pytest.raises(GachonError) as exc:
            await c.get_html("/course/view.php", {"id": 1, "token": "secret"})
    assert "secret" not in str(exc.value)
    assert COOKIE not in str(exc.value)


async def test_no_write_methods() -> None:
    public = {n for n in dir(CyberCampusClient) if not n.startswith("_")}
    assert public == {"get_html", "get_download", "last_url", "aclose"}


# ── 속도 제한 ─────────────────────────────────────────────


async def test_rate_limit_spacing(respx_mock: respx.MockRouter) -> None:
    starts: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        starts.append(time.monotonic())
        return httpx.Response(200, html=LOGGED_IN_HTML)

    respx_mock.get("/").mock(side_effect=handler)
    async with make_client(min_interval=0.1) as c:
        for _ in range(3):
            await c.get_html("/")
    gaps = [b - a for a, b in zip(starts, starts[1:], strict=False)]
    assert all(g >= 0.095 for g in gaps), gaps


async def test_rate_limit_shared_across_clients_and_concurrency_one(
    respx_mock: respx.MockRouter,
) -> None:
    import asyncio

    active = 0
    peak = 0
    starts: list[float] = []

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal active, peak
        starts.append(time.monotonic())
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1
        return httpx.Response(200, html=LOGGED_IN_HTML)

    respx_mock.get("/").mock(side_effect=handler)
    async with make_client(min_interval=0.05) as a, make_client(min_interval=0.05) as b:
        await asyncio.gather(a.get_html("/"), b.get_html("/"), a.get_html("/"))
    assert peak == 1
    starts.sort()
    assert all(y - x >= 0.045 for x, y in zip(starts, starts[1:], strict=False))


def test_min_interval_env_floor(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GACHON_MCP_MIN_INTERVAL", "0.1")
    assert config._min_interval_from_env() == 0.5
    monkeypatch.setenv("GACHON_MCP_MIN_INTERVAL", "2.5")
    assert config._min_interval_from_env() == 2.5
    monkeypatch.setenv("GACHON_MCP_MIN_INTERVAL", "abc")
    assert config._min_interval_from_env() == 1.0


# ── 다운로드 ─────────────────────────────────────────────


@pytest.mark.parametrize(
    ("header", "attachment", "filename"),
    [
        ('attachment; filename="lecture.pdf"', True, "lecture.pdf"),
        ("attachment; filename*=UTF-8''%EA%B0%95%EC%9D%98%201.pdf", True, "강의 1.pdf"),
        (
            "attachment; filename=\"fallback.pdf\"; filename*=utf-8''%ED%95%9C%EA%B8%80.pdf",
            True,
            "한글.pdf",
        ),
        ('attachment; filename="%EA%B0%95%EC%9D%98.pptx"', True, "강의.pptx"),
        # UTF-8 바이트가 latin-1로 읽힌 깨진 이름
        ('attachment; filename="' + "강의.pdf".encode().decode("latin-1") + '"', True, "강의.pdf"),
        ('inline; filename="a.pdf"', False, "a.pdf"),
        ('attachment; filename="../../etc/passwd"', True, "passwd"),
        ("attachment", True, None),
        (None, False, None),
    ],
)
def test_parse_content_disposition(
    header: str | None, attachment: bool, filename: str | None
) -> None:
    assert parse_content_disposition(header) == (attachment, filename)


async def test_get_download_raw_utf8_filename(respx_mock: respx.MockRouter) -> None:
    raw_cd = 'attachment; filename="1주차 강의.pdf"'.encode()
    respx_mock.get("/local/ubdoc/download.php").respond(
        200,
        content=b"%PDF-1.4 data",
        headers=[(b"Content-Type", b"application/pdf"), (b"Content-Disposition", raw_cd)],
    )
    async with make_client() as c:
        d = await c.get_download("/local/ubdoc/download.php", {"id": 1, "tp": "m", "pg": "ubfile"})
    assert d.content == b"%PDF-1.4 data"
    assert d.content_type == "application/pdf"
    assert d.filename == "1주차 강의.pdf"
    assert d.is_attachment is True
    assert d.final_url.startswith(BASE + "/local/ubdoc/download.php")


async def test_get_download_too_large(
    respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(config, "MAX_DOWNLOAD_BYTES", 10)
    respx_mock.get("/big.pdf").respond(200, content=b"x" * 11)
    async with make_client() as c:
        with pytest.raises(GachonError):
            await c.get_download("/big.pdf")


async def test_get_download_login_page_is_session_expired(respx_mock: respx.MockRouter) -> None:
    respx_mock.get("/local/ubdoc/download.php").respond(200, html=LOGIN_FORM_HTML)
    async with make_client() as c:
        with pytest.raises(SessionExpiredError):
            await c.get_download("/local/ubdoc/download.php?id=1&tp=m&pg=ubfile")


# ── iCal ────────────────────────────────────────────────


async def test_fetch_ical_without_cookie(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get("/calendar/export_execute.php").respond(
        200, text="BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"
    )
    url = BASE + "/calendar/export_execute.php?preset_what=all&authtoken=fake"
    body = await fetch_ical(url)
    assert body.startswith("BEGIN:VCALENDAR")
    assert "cookie" not in route.calls.last.request.headers


async def test_fetch_ical_rejects_other_host() -> None:
    with pytest.raises(BlockedPathError):
        await fetch_ical("https://example.com/calendar/export_execute.php")


async def test_fetch_ical_invalid_body(respx_mock: respx.MockRouter) -> None:
    respx_mock.get("/calendar/export_execute.php").respond(200, html="<html></html>")
    with pytest.raises(GachonError) as exc:
        await fetch_ical(BASE + "/calendar/export_execute.php?authtoken=fake")
    assert "fake" not in exc.value.user_message


async def test_request_urls_not_logged(
    respx_mock: respx.MockRouter, caplog: pytest.LogCaptureFixture
) -> None:
    """MCP SDK가 루트 로거를 INFO로 둬도 요청 URL(토큰 포함)이 로그에 남지 않는다."""
    from gachon_mcp.server import build_server

    build_server()
    secret = "calendartoken0000"
    url = f"{config.BASE_URL}/calendar/export_execute.php?userid=1&authtoken={secret}"
    respx_mock.get(url).respond(200, text="BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n")
    with caplog.at_level(logging.INFO):
        await fetch_ical(url)
    assert secret not in caplog.text
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
