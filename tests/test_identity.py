"""본인 이름 읽기와 도구 출력 가리기."""

from __future__ import annotations

import httpx
import pytest
import respx
from pydantic import BaseModel

from gachon_mcp import cli, privacy
from gachon_mcp.auth import store
from gachon_mcp.http import CyberCampusClient
from gachon_mcp.parsers.identity import parse_own_name
from gachon_mcp.privacy import scrub_obj, scrub_text

FAKE_NAME = "홍길동"

HEADER_FULL = f"""
<html><body>
<nav class="navbar"><div class="usermenu"><ul class="nav nav-pills">
  <li class="user-info-menu">
    <a class="user-info-popover" href="#">{FAKE_NAME}</a>
    <div class="user-info-box popover-box"><div class="user-info-container">
      <div class="user-info-picture"><img alt="{FAKE_NAME} 사진" class="userpicture">
        <h4>
          {FAKE_NAME}
        </h4>
        <p class="department">가짜학과</p></div>
    </div></div>
  </li>
</ul></div></nav>
<a href="/login/logout.php?sesskey=x">로그아웃</a>
<div class="content">본문</div>
</body></html>
"""

HEADER_POPOVER_ONLY = f"""
<ul class="nav"><li class="user-info-menu">
  <a class="user-info-popover" href="#">  {FAKE_NAME}  </a>
</li></ul>
"""


def test_parse_own_name_from_picture_h4() -> None:
    assert parse_own_name(HEADER_FULL) == FAKE_NAME


def test_parse_own_name_falls_back_to_popover_link() -> None:
    assert parse_own_name(HEADER_POPOVER_ONLY) == FAKE_NAME


def test_parse_own_name_prefers_h4() -> None:
    html = (
        '<li class="user-info-menu"><a class="user-info-popover">메뉴</a></li>'
        f'<div class="user-info-picture"><h4>{FAKE_NAME}</h4></div>'
    )
    assert parse_own_name(html) == FAKE_NAME


@pytest.mark.parametrize(
    "html",
    [
        "<div>헤더 없음</div>",
        '<div class="user-info-picture"><h4>홍</h4></div>',
        '<div class="user-info-picture"><h4>  </h4></div>',
    ],
)
def test_parse_own_name_none(html: str) -> None:
    assert parse_own_name(html) is None


async def test_get_html_remembers_own_name(respx_mock: respx.MockRouter) -> None:
    respx_mock.get("/course/view.php").mock(return_value=httpx.Response(200, html=HEADER_FULL))
    async with CyberCampusClient("fakecookie", min_interval=0) as c:
        await c.get_html("/course/view.php", {"id": 1})
    assert privacy.get_own_name() == FAKE_NAME
    assert store.load_own_name() == FAKE_NAME


async def test_get_html_overwrites_stale_stored_name(respx_mock: respx.MockRouter) -> None:
    store.save_own_name("김철수")
    privacy.clear_own_name()  # 메모리는 비었고 키체인에는 다른 이름이 있는 상태
    respx_mock.get("/my/").mock(return_value=httpx.Response(200, html=HEADER_FULL))
    async with CyberCampusClient("fakecookie", min_interval=0) as c:
        await c.get_html("/my/")
    assert privacy.get_own_name() == FAKE_NAME
    assert store.load_own_name() == FAKE_NAME


async def test_get_html_keeps_memory_name(respx_mock: respx.MockRouter) -> None:
    privacy.set_own_name("김철수")
    respx_mock.get("/my/").mock(return_value=httpx.Response(200, html=HEADER_FULL))
    async with CyberCampusClient("fakecookie", min_interval=0) as c:
        await c.get_html("/my/")
    assert privacy.get_own_name() == "김철수"
    assert store.load_own_name() is None


async def test_get_html_survives_name_failure(
    respx_mock: respx.MockRouter, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(name: str) -> None:
        raise RuntimeError("keychain locked")

    monkeypatch.setattr(store, "save_own_name", boom)
    respx_mock.get("/my/").mock(return_value=httpx.Response(200, html=HEADER_FULL))
    async with CyberCampusClient("fakecookie", min_interval=0) as c:
        html = await c.get_html("/my/")
    assert "본문" in html


def test_new_process_loads_name_from_store() -> None:
    store.save_own_name(FAKE_NAME)
    # conftest가 메모리를 '아직 안 불러옴' 상태로 두었으므로 첫 scrub이 키체인에서 읽는다
    assert scrub_text(f"{FAKE_NAME} 학생 잘했습니다") == "(본인) 학생 잘했습니다"


class Feedback(BaseModel):
    title: str
    feedback: str | None = None


def test_scrub_obj_masks_name_in_nested_values() -> None:
    privacy.set_own_name(FAKE_NAME)
    data = {
        "grade_feedback": f"{FAKE_NAME}님, 010-1234-5678로 연락 주세요.",
        "items": [
            {"name": "과제 1", "feedback": f"좋아요 {FAKE_NAME}학생"},
            Feedback(title="퀴즈", feedback=f"({FAKE_NAME}) 접속 IP 10.0.0.1"),
        ],
        "tuple": (f"x{FAKE_NAME}y", 3),
    }
    assert scrub_obj(data) == {
        "grade_feedback": "(본인)님, [전화번호]로 연락 주세요.",
        "items": [
            {"name": "과제 1", "feedback": "좋아요 (본인)학생"},
            {"title": "퀴즈", "feedback": "((본인)) 접속 IP [IP]"},
        ],
        "tuple": ("x(본인)y", 3),
    }


def test_scrub_without_name_is_unchanged() -> None:
    data = {"feedback": f"{FAKE_NAME}님 수고했어요", "n": [1, "a"]}
    assert scrub_obj(data) == data
    assert privacy.get_own_name() is None


def test_logout_clears_name(capsys: pytest.CaptureFixture[str]) -> None:
    store.save_session("fakecookie")
    store.save_own_name(FAKE_NAME)
    privacy.set_own_name(FAKE_NAME)
    store.clear()
    assert store.load_own_name() is None
    assert privacy.get_own_name() is None
    assert scrub_text(FAKE_NAME) == FAKE_NAME


def test_cli_logout_clears_name(capsys: pytest.CaptureFixture[str]) -> None:
    store.save_own_name(FAKE_NAME)
    privacy.set_own_name(FAKE_NAME)
    assert cli.main(["logout"]) == 0
    assert store.load_own_name() is None
    assert privacy.get_own_name() is None
