from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from mcp import Client
from mcp.server.mcpserver import MCPServer
from pptx import Presentation

from gachon_mcp import config, materials
from gachon_mcp.auth import store
from gachon_mcp.errors import GachonError
from gachon_mcp.tools import materials as materials_tools
from gachon_mcp.tools.materials import parse_pages, render_pages

Load = Callable[[str], str]
SAMPLES = Path(__file__).parent / "fixtures" / "materials" / "samples"
DOWNLOAD = "/local/ubdoc/download.php"
WORKER = "/local/ubdoc/worker.php"
FAKE_FILE_URL = "fake-viewer-file-url"
FOLDER_FILE = (
    "https://cyber.gachon.ac.kr/pluginfile.php/1591811/mod_folder/content/0/"
    "Machine-Learning-module-2-3-SVM_0910.pdf?forcedownload=1"
)


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config, "MIN_INTERVAL_S", 0)
    monkeypatch.setattr(config, "cache_dir", lambda: tmp_path)
    store.save_session("test-cookie")


def _server() -> MCPServer:
    mcp = MCPServer("t")
    materials_tools.register(mcp)
    return mcp


def _pdf() -> bytes:
    return (SAMPLES / "dummy.pdf").read_bytes()


def _attachment(content: bytes, filename: str, content_type: str) -> dict[str, Any]:
    return {
        "content": content,
        "headers": {
            "content-type": content_type,
            "content-disposition": f'attachment; filename="{filename}"',
        },
    }


def _state(file_download: str | None = "1", state_code: str = "100") -> httpx.Response:
    """뷰어 상태 조회(worker.php checkState) 응답. 값은 모두 가짜다."""
    data: dict[str, object] = {
        "file_url": FAKE_FILE_URL,
        "file_id": "x",
        "owner_id": "x",
        "state_code": state_code,
        "state_message": "Complete",
    }
    if file_download is not None:
        data["file_download"] = file_download
    return httpx.Response(
        200, content=json.dumps(data).encode(), headers={"content-type": "text/html"}
    )


def _allow(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(WORKER).mock(return_value=_state())


async def _call(name: str, args: dict[str, Any]) -> Any:
    async with Client(_server()) as c:
        return await c.call_tool(name, args)


async def test_tools_registered() -> None:
    names = {t.name for t in await _server().list_tools()}
    assert {"get_material_text", "list_folder"} <= names


async def test_list_folder(respx_mock: respx.MockRouter, load_fixture: Load) -> None:
    route = respx_mock.get("/mod/folder/view.php").respond(
        200, html=load_fixture("materials/folder.html")
    )
    result = await _call("list_folder", {"cmid": 1215158})
    assert not result.is_error
    assert dict(route.calls.last.request.url.params) == {"id": "1215158"}
    data = result.structured_content
    assert data["cmid"] == 1215158
    assert len(data["files"]) == 3
    assert data["files"][1]["url"] == FOLDER_FILE


async def test_get_material_text_ubfile_pdf(respx_mock: respx.MockRouter) -> None:
    _allow(respx_mock)
    respx_mock.get(DOWNLOAD).respond(200, **_attachment(_pdf(), "lecture.pdf", "application/pdf"))
    result = await _call("get_material_text", {"cmid": 1208171})
    assert not result.is_error
    data = result.structured_content
    assert data["allowed"] is True and data["supported"] is True
    assert data["name"] == "lecture.pdf"
    assert data["format"] == "pdf"
    assert data["total_pages"] == 3
    assert data["returned_pages"] == [1, 2, 3]
    assert data["truncated"] is False
    assert "=== 페이지 1/3 ===\nDummy page one alpha" in data["text"]
    assert "=== 페이지 3/3 ===\nDummy page three gamma" in data["text"]


async def test_get_material_text_html_not_allowed(
    respx_mock: respx.MockRouter, load_fixture: Load
) -> None:
    _allow(respx_mock)
    respx_mock.get(DOWNLOAD).respond(200, html="<html><body><p>권한 없음</p></body></html>")
    respx_mock.get("/mod/ubfile/view.php").respond(
        200, html=load_fixture("materials/ubfile_view.html")
    )
    result = await _call("get_material_text", {"cmid": 1208171})
    assert not result.is_error
    data = result.structured_content
    assert data["allowed"] is False
    assert data["name"] == "00과목 소개"
    assert data["text"] == ""
    assert "다운로드가 허용되지 않아" in data["message"]
    assert list(Path(config.cache_dir()).glob("materials/*")) == []


async def test_get_material_text_page_range(respx_mock: respx.MockRouter) -> None:
    _allow(respx_mock)
    respx_mock.get(DOWNLOAD).respond(200, **_attachment(_pdf(), "a.pdf", "application/pdf"))
    result = await _call("get_material_text", {"cmid": 1, "pages": "2-3"})
    data = result.structured_content
    assert data["returned_pages"] == [2, 3]
    assert "alpha" not in data["text"]
    assert data["text"].startswith("=== 페이지 2/3 ===\nDummy page two beta")


async def test_get_material_text_truncates(respx_mock: respx.MockRouter) -> None:
    long_pages = [f"page {i} " + "x" * 400 for i in range(1, 4)]
    prs = Presentation()
    for body in long_pages:
        slide = prs.slides.add_slide(prs.slide_layouts[5])
        title = slide.shapes.title
        assert title is not None
        title.text = body
    buf = io.BytesIO()
    prs.save(buf)
    ct = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    _allow(respx_mock)
    respx_mock.get(DOWNLOAD).respond(200, **_attachment(buf.getvalue(), "s.pptx", ct))
    result = await _call("get_material_text", {"cmid": 2, "max_chars": 1000})
    data = result.structured_content
    assert data["format"] == "pptx"
    assert data["truncated"] is True
    assert len(data["text"]) == 1000
    assert data["returned_pages"] == [1, 2, 3]
    assert "=== 슬라이드 1/3 ===" in data["text"]
    assert 'pages="3-"' in data["message"]


async def test_get_material_text_cache_hit_and_clear(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(url__startswith="https://cyber.gachon.ac.kr/pluginfile.php/")
    route.respond(200, **_attachment(_pdf(), "svm.pdf", "application/pdf"))
    first = await _call("get_material_text", {"url": FOLDER_FILE})
    second = await _call("get_material_text", {"url": FOLDER_FILE, "pages": "1"})
    assert route.call_count == 1
    assert first.structured_content["total_pages"] == 3
    assert second.structured_content["returned_pages"] == [1]
    assert materials.clear_cache() == 1  # 원본 .bin은 저장하지 않고 .json만 남는다
    await _call("get_material_text", {"url": FOLDER_FILE})
    assert route.call_count == 2


async def test_get_material_text_unsupported_format(respx_mock: respx.MockRouter) -> None:
    _allow(respx_mock)
    respx_mock.get(DOWNLOAD).respond(
        200, **_attachment(b"HWP Document File", "report.hwp", "application/x-hwp")
    )
    result = await _call("get_material_text", {"cmid": 3})
    data = result.structured_content
    assert data["allowed"] is True and data["supported"] is False
    assert data["format"] == "hwp"
    assert "텍스트로 바꿀 수 없습니다" in data["message"]


async def test_get_material_text_blocks_non_pluginfile(respx_mock: respx.MockRouter) -> None:
    result = await _call(
        "get_material_text", {"url": "https://cyber.gachon.ac.kr/mod/ubfile/view.php?id=1"}
    )
    assert result.is_error
    assert not respx_mock.calls


@pytest.mark.parametrize(
    "args",
    [{}, {"cmid": 1, "url": FOLDER_FILE}, {"cmid": 1, "max_chars": 10}],
)
async def test_get_material_text_invalid_args(args: dict[str, Any]) -> None:
    result = await _call("get_material_text", args)
    assert result.is_error


def test_parse_pages() -> None:
    assert parse_pages(None, 3) == [1, 2, 3]
    assert parse_pages("1-5", 3) == [1, 2, 3]
    assert parse_pages("3", 5) == [3]
    assert parse_pages("2,4-5,4", 6) == [2, 4, 5]
    assert parse_pages("4-", 6) == [4, 5, 6]
    assert parse_pages("1", 0) == []
    for bad in ("abc", "3-1", "0", "-", "1-2-3"):
        with pytest.raises(GachonError):
            parse_pages(bad, 5)
    with pytest.raises(GachonError, match="전체 5쪽"):
        parse_pages("9", 5)


def test_render_pages_exact_boundary() -> None:
    pages = ["a", "b"]
    block = "=== 부분 1/2 ===\na\n"
    text, returned, next_page = render_pages(pages, [1, 2], "docx", len(block))
    assert text == block
    assert returned == [1]
    assert next_page == 2


@pytest.mark.parametrize("file_download", ["0", None])
async def test_get_material_text_viewer_denied(
    respx_mock: respx.MockRouter, load_fixture: Load, file_download: str | None
) -> None:
    """뷰어가 다운로드를 허용하지 않으면 download.php를 부르지 않는다(리뷰 M1)."""
    respx_mock.post(WORKER).mock(return_value=_state(file_download))
    download = respx_mock.get(DOWNLOAD)
    download.respond(200, **_attachment(_pdf(), "lecture.pdf", "application/pdf"))
    respx_mock.get("/mod/ubfile/view.php").respond(
        200, html=load_fixture("materials/ubfile_view.html")
    )
    result = await _call("get_material_text", {"cmid": 1208171})
    assert not result.is_error
    data = result.structured_content
    assert data["allowed"] is False
    assert data["text"] == ""
    assert not download.called
    assert FAKE_FILE_URL not in json.dumps(data, ensure_ascii=False)
    assert all(FAKE_FILE_URL not in getattr(part, "text", "") for part in result.content)


async def test_get_material_text_viewer_state_not_leaked(respx_mock: respx.MockRouter) -> None:
    _allow(respx_mock)
    respx_mock.get(DOWNLOAD).respond(200, **_attachment(_pdf(), "lecture.pdf", "application/pdf"))
    result = await _call("get_material_text", {"cmid": 1208171})
    assert not result.is_error
    assert result.structured_content["allowed"] is True
    assert FAKE_FILE_URL not in json.dumps(result.structured_content, ensure_ascii=False)
    assert all(FAKE_FILE_URL not in getattr(part, "text", "") for part in result.content)


async def test_get_material_text_viewer_session_expired(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(WORKER).respond(303, headers={"Location": "/login/index.php"})
    download = respx_mock.get(DOWNLOAD)
    result = await _call("get_material_text", {"cmid": 1})
    assert result.is_error
    assert not download.called
