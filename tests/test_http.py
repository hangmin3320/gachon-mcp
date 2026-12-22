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
    MAX_HTML_BYTES,
    CyberCampusClient,
    ResponseTooLargeError,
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
        # 리뷰 M2: 차단 목록에 없던 경로(허용 목록으로 막는다)
        "/report/log/user.php?id=1&course=2",
        "/report/outline/user.php?id=1&course=2&mode=complete",
        "/report/participation/index.php?id=2",
        "/mod/quiz/report.php?id=1&mode=overview",
        "/grade/export/xls/index.php?id=2",
        "/grade/report/user/index.php?id=2&userid=0",
        "/report/ubcompletion/progress.php?id=2&userid=99",
        "/mod/assign/view.php?id=1&action=viewpluginassignsubmission&sid=5&plugin=file",
        "/mod/assign/view.php?id=1&action=downloadselected",
        "/mod/assign/view.php?id=1&sid=5",
        "/mod/ubboard/article.php?id=1&bwid=2&user=3",
        "/mod/ubboard/my.php?rownum=1",
        "/mod/assign/view.php?id=1&USERID=3",
        "/mod/assign/view.php?id=1&user_id=3",
        # 리뷰 L1: PATH_INFO, 대소문자, action 변형
        "/user/index.php/x?id=1",
        "/user/index.php/",
        "/login/logout.php/x",
        "/course/view.php/../../user/index.php",
        "/USER/index.php",
        "/ADMIN/",
        "/user/%2569ndex.php",
        "/user\\index.php",
        "/mod/assign/view.php?id=1&action=grad-ing",
        "/mod/assign/view.php?id=1&action=grading1",
        "/mod/assign/view.php?id=1&action[]=grading",
        "/mod/assign/view.php?id=1&action=view&action=grading",
        # 전용 경로는 일반 GET으로 열지 않는다
        "/local/ubdoc/worker.php",
        "/local/ubdoc/?id=1&tp=m&pg=ubfile",
        "/calendar/export_execute.php?userid=1&authtoken=x",
        "/pluginfile.php",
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
        "/report/ubcompletion/user_progress_a.php?id=1",
        "/",
        "/calendar/view.php?view=upcoming",
        "/mod/ubboard/my.php?mc=1&keyfield=subject&keyword=a&page=2",
        "/mod/ubboard/article.php?id=1&bwid=2",
        "/mod/quiz/index.php?id=1",
        "/mod/folder/view.php?id=1",
        "/mod/ubfile/view.php?id=1",
        "/mod/assign/view.php?id=1&action=",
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
    respx_mock.get("/report/ubcompletion/progress.php").respond(
        303, headers={"Location": "/report/ubcompletion/user_progress_a.php?id=1"}
    )
    respx_mock.get("/report/ubcompletion/user_progress_a.php").respond(200, html=LOGGED_IN_HTML)
    async with make_client() as c:
        html = await c.get_html("/report/ubcompletion/progress.php", {"id": 1})
        assert "ok" in html
        assert c.last_url.startswith(BASE + "/report/ubcompletion/user_progress_a.php")


@pytest.mark.parametrize(
    "target",
    [
        "/mod/ubfile/viewer.php?id=1",  # 허용 목록 밖
        "/local/ubdoc/?id=1&tp=m&pg=ubfile",
        "/user/index.php/x?id=1",
        "/report/ubcompletion/progress.php?id=1&userid=99",
    ],
)
async def test_redirect_outside_allowlist_blocked(
    respx_mock: respx.MockRouter, target: str
) -> None:
    respx_mock.get("/course/view.php").respond(302, headers={"Location": target})
    async with make_client() as c:
        with pytest.raises(BlockedPathError):
            await c.get_html("/course/view.php", {"id": 1})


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
    respx_mock.get("/course/view.php").respond(302, headers={"Location": "/course/view.php?id=1"})
    async with make_client() as c:
        with pytest.raises(GachonError) as exc:
            await c.get_html("/course/view.php", {"id": 1})
    assert not isinstance(exc.value, BlockedPathError)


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
    # 쓰기·일반 POST 메서드는 없다. 뷰어 상태 조회 전용 메서드 하나만 예외다(ADR 0003).
    assert public == {"get_html", "get_download", "ubfile_download_allowed", "last_url", "aclose"}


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
    respx_mock.get("/local/ubdoc/download.php").respond(200, content=b"x" * 11)
    async with make_client() as c:
        with pytest.raises(ResponseTooLargeError):
            await c.get_download("/local/ubdoc/download.php", {"id": 1})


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


# ── 포트 (리뷰 L5) ──────────────────────────────────────────


@pytest.mark.parametrize(
    "url",
    [
        "https://cyber.gachon.ac.kr:8443/course/view.php?id=1",
        "https://cyber.gachon.ac.kr:80/course/view.php?id=1",
        "https://cyber.gachon.ac.kr:abc/course/view.php?id=1",
    ],
)
async def test_other_port_blocked(respx_mock: respx.MockRouter, url: str) -> None:
    async with make_client() as c:
        with pytest.raises(BlockedPathError):
            await c.get_html(url)
    assert not respx_mock.calls


async def test_default_port_443_allowed(respx_mock: respx.MockRouter) -> None:
    respx_mock.get("/course/view.php").respond(200, html=LOGGED_IN_HTML)
    async with make_client() as c:
        assert "ok" in await c.get_html("https://cyber.gachon.ac.kr:443/course/view.php?id=1")


async def test_redirect_to_other_port_blocked(respx_mock: respx.MockRouter) -> None:
    respx_mock.get("/course/view.php").respond(
        302, headers={"Location": "https://cyber.gachon.ac.kr:8443/course/view.php?id=1"}
    )
    async with make_client() as c:
        with pytest.raises(BlockedPathError):
            await c.get_html("/course/view.php", {"id": 1})


async def test_fetch_ical_rejects_other_port() -> None:
    with pytest.raises(BlockedPathError):
        await fetch_ical("https://cyber.gachon.ac.kr:8443/calendar/export_execute.php?authtoken=x")


async def test_fetch_ical_allows_userid_only_on_export(respx_mock: respx.MockRouter) -> None:
    respx_mock.get("/calendar/export_execute.php").respond(
        200, text="BEGIN:VCALENDAR\r\nEND:VCALENDAR\r\n"
    )
    url = BASE + "/calendar/export_execute.php?userid=1&authtoken=fake&preset_what=all"
    assert (await fetch_ical(url)).startswith("BEGIN:VCALENDAR")
    with pytest.raises(BlockedPathError):
        await fetch_ical(BASE + "/course/view.php?id=1")
    with pytest.raises(BlockedPathError):
        await fetch_ical(BASE + "/calendar/export_execute.php?userid=1&sid=2&authtoken=fake")


# ── 크기 상한 (리뷰 L3) ──────────────────────────────────────


async def test_get_html_too_large(respx_mock: respx.MockRouter) -> None:
    respx_mock.get("/course/view.php").respond(200, content=b"x" * (MAX_HTML_BYTES + 1))
    async with make_client() as c:
        with pytest.raises(ResponseTooLargeError):
            await c.get_html("/course/view.php", {"id": 1})


async def test_get_html_declared_too_large(respx_mock: respx.MockRouter) -> None:
    respx_mock.get("/course/view.php").respond(
        200, content=b"x", headers={"content-length": str(MAX_HTML_BYTES + 1)}
    )
    async with make_client() as c:
        with pytest.raises(ResponseTooLargeError):
            await c.get_html("/course/view.php", {"id": 1})


async def test_get_html_decodes_charset(respx_mock: respx.MockRouter) -> None:
    respx_mock.get("/course/view.php").respond(
        200,
        content="<p>한글</p>".encode("euc-kr"),
        headers={"content-type": "text/html; charset=euc-kr"},
    )
    async with make_client() as c:
        assert "한글" in await c.get_html("/course/view.php", {"id": 1})


async def test_fetch_ical_too_large(respx_mock: respx.MockRouter) -> None:
    respx_mock.get("/calendar/export_execute.php").respond(
        200, content=b"BEGIN:VCALENDAR" + b"x" * MAX_HTML_BYTES
    )
    with pytest.raises(ResponseTooLargeError):
        await fetch_ical(BASE + "/calendar/export_execute.php?authtoken=fake")


async def test_get_html_total_timeout(
    respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    from gachon_mcp import http as http_mod

    monkeypatch.setattr(http_mod, "TOTAL_TIMEOUT_S", 0.05)

    async def slow(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(1)
        return httpx.Response(200, html=LOGGED_IN_HTML)

    respx_mock.get("/course/view.php").mock(side_effect=slow)
    async with make_client() as c:
        with pytest.raises(GachonError) as exc:
            await c.get_html("/course/view.php", {"id": 1})
    assert "시간" in exc.value.user_message


# ── 리다이렉트 대상 검사 함수 (리뷰 L2) ──────────────────────────


async def test_get_download_check_applies_to_redirect(respx_mock: respx.MockRouter) -> None:
    seen: list[str] = []

    def check(url: str) -> None:
        seen.append(url)
        raise BlockedPathError()

    respx_mock.get("/local/ubdoc/download.php").respond(
        302, headers={"Location": "/pluginfile.php/1/mod_folder/content/0/a.pdf"}
    )
    target = respx_mock.get(url__startswith=BASE + "/pluginfile.php/")
    async with make_client() as c:
        with pytest.raises(BlockedPathError):
            await c.get_download("/local/ubdoc/download.php", {"id": 1}, check=check)
    assert len(seen) == 1 and "/pluginfile.php/1/" in seen[0]
    assert not target.called


# ── 다운로드 허용 상태 조회 (리뷰 M1, ADR 0003) ─────────────────────

WORKER = "/local/ubdoc/worker.php"
FAKE_FILE_URL = "fake-viewer-file-url"


def _state(**over: object) -> dict[str, object]:
    data: dict[str, object] = {
        "created_at": 1,
        "file_name": "x",
        "file_url": FAKE_FILE_URL,
        "organization_code": "gachon",
        "owner_id": "x",
        "state_code": "100",
        "state_message": "Complete",
        "state_uploading": 0,
        "updated_at": 1,
        "file_id": "x",
        "file_realname": "x",
        "fileuser": "x",
        "file_download": "1",
    }
    data.update(over)
    return {k: v for k, v in data.items() if v is not None}


def _json_html(data: object) -> httpx.Response:
    import json

    return httpx.Response(
        200, content=json.dumps(data).encode(), headers={"content-type": "text/html"}
    )


async def test_ubfile_download_allowed_request_shape(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.post(WORKER).mock(return_value=_json_html(_state()))
    async with make_client() as c:
        assert await c.ubfile_download_allowed(1208171) is True
    req = route.calls.last.request
    assert req.method == "POST"
    assert str(req.url) == BASE + WORKER
    assert req.content == b"job=checkState&id=1208171&tp=m&pg=ubfile&item=&fid="
    assert req.headers["content-type"] == "application/x-www-form-urlencoded"
    assert req.headers["x-requested-with"] == "XMLHttpRequest"
    assert req.headers["referer"] == BASE + "/local/ubdoc/?id=1208171&tp=m&pg=ubfile"
    assert req.headers["cookie"] == f"MoodleSession={COOKIE}"


@pytest.mark.parametrize(
    "response",
    [
        _json_html(_state(file_download="0")),
        _json_html(_state(file_download=None)),  # 없으면 0으로 본다
        _json_html(_state(file_download="")),
        _json_html(_state(state_code="201")),
        _json_html(_state(state_code="300")),
        _json_html(_state(state_code=None)),
        _json_html({"state_code": "200", "state_message": "Wrong Access"}),
        _json_html(["100", "1"]),
        httpx.Response(200, text="not json"),
        httpx.Response(200, text=""),
        httpx.Response(302, headers={"Location": "https://doc.coursemos.co.kr/x"}),
    ],
)
async def test_ubfile_download_denied(
    respx_mock: respx.MockRouter, response: httpx.Response
) -> None:
    respx_mock.post(WORKER).mock(return_value=response)
    async with make_client() as c:
        assert await c.ubfile_download_allowed(1) is False


async def test_ubfile_download_allowed_numeric_values(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(WORKER).mock(return_value=_json_html(_state(state_code=100, file_download=1)))
    async with make_client() as c:
        assert await c.ubfile_download_allowed(1) is True


@pytest.mark.parametrize("cmid", [0, -1, True])
async def test_ubfile_download_allowed_invalid_cmid(
    respx_mock: respx.MockRouter, cmid: int
) -> None:
    async with make_client() as c:
        assert await c.ubfile_download_allowed(cmid) is False
    assert not respx_mock.calls


@pytest.mark.parametrize("target", ["/login/index.php", BASE + "/login.php"])
async def test_ubfile_download_allowed_session_expired(
    respx_mock: respx.MockRouter, target: str
) -> None:
    respx_mock.post(WORKER).respond(303, headers={"Location": target})
    async with make_client() as c:
        with pytest.raises(SessionExpiredError):
            await c.ubfile_download_allowed(1)


async def test_ubfile_download_allowed_login_form_is_session_expired(
    respx_mock: respx.MockRouter,
) -> None:
    respx_mock.post(WORKER).respond(200, html=LOGIN_FORM_HTML)
    async with make_client() as c:
        with pytest.raises(SessionExpiredError):
            await c.ubfile_download_allowed(1)


async def test_ubfile_download_allowed_does_not_follow_redirect(
    respx_mock: respx.MockRouter,
) -> None:
    respx_mock.post(WORKER).respond(302, headers={"Location": "/course/view.php?id=1"})
    other = respx_mock.get("/course/view.php")
    async with make_client() as c:
        assert await c.ubfile_download_allowed(1) is False
    assert not other.called


async def test_worker_not_reachable_by_get(respx_mock: respx.MockRouter) -> None:
    async with make_client() as c:
        with pytest.raises(BlockedPathError):
            await c.get_html(WORKER)
        with pytest.raises(BlockedPathError):
            await c.get_download(WORKER, {"job": "checkState", "id": 1})
    assert not respx_mock.calls


async def test_ubfile_download_allowed_uses_rate_limit(respx_mock: respx.MockRouter) -> None:
    starts: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        starts.append(time.monotonic())
        if request.method == "POST":
            return _json_html(_state())
        return httpx.Response(200, html=LOGGED_IN_HTML)

    respx_mock.post(WORKER).mock(side_effect=handler)
    respx_mock.get("/").mock(side_effect=handler)
    async with make_client(min_interval=0.1) as c:
        await c.get_html("/")
        await c.ubfile_download_allowed(1)
    assert starts[1] - starts[0] >= 0.095
