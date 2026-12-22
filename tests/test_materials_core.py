"""fetch, extract 단위 테스트. 더미 파일만 쓴다(실제 강의자료 금지)."""

from __future__ import annotations

import io
import json
from pathlib import Path

import httpx
import pytest
import respx
from docx import Document
from pptx import Presentation
from pptx.util import Inches

from gachon_mcp import config
from gachon_mcp.auth import store
from gachon_mcp.errors import (
    BlockedPathError,
    DownloadNotAllowedError,
    GachonError,
    SessionExpiredError,
)
from gachon_mcp.http import CyberCampusClient
from gachon_mcp.materials.extract import (
    ExtractedDoc,
    UnsupportedFormat,
    chunk_text,
    detect_format,
    extract_text,
)
from gachon_mcp.materials.fetch import check_material_url, download_ubfile, download_url

SAMPLES = Path(__file__).parent / "fixtures" / "materials" / "samples"
PDF_CT = "application/pdf"
BOARD_URL = (
    "https://cyber.gachon.ac.kr/pluginfile.php/1575907/mod_ubboard/attachment/1177733/"
    "%5B%ED%95%99%EC%83%9D%EC%9A%A9%5D%20%EC%9C%A0%EC%9D%98%EC%82%AC%ED%95%AD.pdf"
    "?forcedownload=1"
)
FOLDER_URL = (
    "https://cyber.gachon.ac.kr/pluginfile.php/1591811/mod_folder/content/0/a.pdf?forcedownload=1"
)


def dummy_pdf() -> bytes:
    return (SAMPLES / "dummy.pdf").read_bytes()


def dummy_pptx() -> bytes:
    prs = Presentation()
    for i in (1, 2):
        slide = prs.slides.add_slide(prs.slide_layouts[5])
        title = slide.shapes.title
        assert title is not None
        title.text = f"Slide title {i}"
        box = slide.shapes.add_textbox(Inches(1), Inches(2), Inches(4), Inches(1))
        box.text_frame.text = f"body text {i}"
        notes_frame = slide.notes_slide.notes_text_frame
        assert notes_frame is not None
        notes_frame.text = f"speaker note {i}"
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def dummy_docx() -> bytes:
    doc = Document()
    doc.add_paragraph("첫 문단입니다.")
    table = doc.add_table(rows=2, cols=2)
    table.cell(0, 0).text = "주차"
    table.cell(0, 1).text = "내용"
    table.cell(1, 0).text = "1"
    table.cell(1, 1).text = "소개"
    doc.add_paragraph("마지막 문단.")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def _env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config, "MIN_INTERVAL_S", 0)
    monkeypatch.setattr(config, "cache_dir", lambda: tmp_path)
    store.save_session("test-cookie")


# ── extract ───────────────────────────────────────────────


def test_extract_pdf_pages() -> None:
    doc = extract_text(dummy_pdf(), "x.pdf", PDF_CT)
    assert isinstance(doc, ExtractedDoc)
    assert doc.format == "pdf"
    assert doc.pages == ["Dummy page one alpha", "Dummy page two beta", "Dummy page three gamma"]


def test_extract_pptx_slides_and_notes() -> None:
    doc = extract_text(dummy_pptx(), "slides.pptx", None)
    assert isinstance(doc, ExtractedDoc)
    assert doc.format == "pptx"
    assert len(doc.pages) == 2
    assert "Slide title 1" in doc.pages[0]
    assert "body text 1" in doc.pages[0]
    assert "[노트]\nspeaker note 1" in doc.pages[0]
    assert "speaker note 2" in doc.pages[1]


def test_extract_docx_paragraphs_and_tables() -> None:
    doc = extract_text(dummy_docx(), "doc.docx", None)
    assert isinstance(doc, ExtractedDoc)
    assert doc.format == "docx"
    assert doc.pages == ["첫 문단입니다.\n주차 | 내용\n1 | 소개\n마지막 문단."]


def test_extract_txt_and_md_encodings() -> None:
    txt = extract_text("한글 텍스트".encode("cp949"), "a.txt", "text/plain")
    assert isinstance(txt, ExtractedDoc)
    assert txt.pages == ["한글 텍스트"]
    md = extract_text(b"\xef\xbb\xbf# Title\nbody", "README.md", None)
    assert isinstance(md, ExtractedDoc)
    assert md.format == "md"
    assert md.pages == ["# Title\nbody"]


@pytest.mark.parametrize(
    ("data", "name", "fmt"),
    [
        (b"HWP Document File", "report.hwp", "hwp"),
        (b"\x89PNG\r\n", "img.png", "png"),
        (b"PK\x03\x04garbage", "bundle.zip", "zip"),
        (b"\x00\x01", None, "unknown"),
    ],
)
def test_extract_unsupported(data: bytes, name: str | None, fmt: str) -> None:
    result = extract_text(data, name, "application/octet-stream")
    assert isinstance(result, UnsupportedFormat)
    assert result.format == fmt


def test_detect_format_without_filename() -> None:
    assert detect_format(dummy_pdf(), None, None) == "pdf"
    assert detect_format(dummy_pptx(), None, "application/octet-stream") == "pptx"
    assert detect_format(dummy_docx(), None, None) == "docx"


def test_extract_corrupt_pdf_raises_clean_error() -> None:
    with pytest.raises(GachonError, match="텍스트로 바꾸지 못했습니다"):
        extract_text(b"%PDF-1.4 broken", "x.pdf", PDF_CT)


def test_chunk_text_splits_long_input() -> None:
    chunks = chunk_text(["a" * 10, "b" * 10, "c" * 25], size=20)
    assert chunks == ["a" * 10, "b" * 10, "c" * 20, "c" * 5]


# ── fetch ─────────────────────────────────────────────────


def _pdf_response(route: respx.Route, filename: str = "lecture.pdf") -> None:
    route.respond(
        200,
        content=dummy_pdf(),
        headers={
            "content-type": PDF_CT,
            "content-disposition": f'attachment; filename="{filename}"',
        },
    )


WORKER = "/local/ubdoc/worker.php"


def _state(state_code: str = "100", file_download: str | None = "1") -> httpx.Response:
    """뷰어 상태 조회(worker.php checkState) 응답. 값은 모두 가짜다."""
    data: dict[str, object] = {
        "file_url": "fake-viewer-file-url",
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


async def test_download_ubfile_attachment(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(WORKER).mock(return_value=_state())
    route = respx_mock.get("/local/ubdoc/download.php")
    _pdf_response(route)
    async with CyberCampusClient() as c:
        d = await download_ubfile(c, 1208171)
    assert d.filename == "lecture.pdf"
    assert d.content.startswith(b"%PDF-")
    params = dict(route.calls.last.request.url.params)
    assert params == {"id": "1208171", "tp": "m", "pg": "ubfile"}


async def test_download_ubfile_html_not_allowed(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(WORKER).mock(return_value=_state())
    respx_mock.get("/local/ubdoc/download.php").respond(
        200, html="<html><body><p>다운로드가 허용되지 않습니다.</p></body></html>"
    )
    async with CyberCampusClient() as c:
        with pytest.raises(DownloadNotAllowedError):
            await download_ubfile(c, 1)


async def test_download_ubfile_inline_not_allowed(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(WORKER).mock(return_value=_state())
    respx_mock.get("/local/ubdoc/download.php").respond(
        200, content=dummy_pdf(), headers={"content-type": PDF_CT}
    )
    async with CyberCampusClient() as c:
        with pytest.raises(DownloadNotAllowedError):
            await download_ubfile(c, 1)


async def test_download_ubfile_offsite_redirect_not_allowed(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(WORKER).mock(return_value=_state())
    respx_mock.get("/local/ubdoc/download.php").respond(
        302, headers={"location": "https://doc.coursemos.co.kr/viewer?x=1"}
    )
    async with CyberCampusClient() as c:
        with pytest.raises(DownloadNotAllowedError):
            await download_ubfile(c, 1)


@pytest.mark.parametrize(
    "state",
    [
        _state(file_download="0"),
        _state(file_download=None),
        _state(state_code="201"),
        _state(state_code="300"),
        httpx.Response(200, text="<html>not json</html>"),
    ],
)
async def test_download_ubfile_denied_by_viewer_state(
    respx_mock: respx.MockRouter, state: httpx.Response
) -> None:
    """뷰어가 다운로드를 허용하지 않으면 download.php를 부르지 않는다(리뷰 M1)."""
    worker = respx_mock.post(WORKER).mock(return_value=state)
    download = respx_mock.get("/local/ubdoc/download.php")
    _pdf_response(download)
    async with CyberCampusClient() as c:
        with pytest.raises(DownloadNotAllowedError):
            await download_ubfile(c, 1)
    assert worker.called
    assert not download.called


async def test_download_ubfile_checks_state_before_download(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(WORKER).mock(return_value=_state())
    _pdf_response(respx_mock.get("/local/ubdoc/download.php"))
    async with CyberCampusClient() as c:
        await download_ubfile(c, 7)
    methods = [call.request.method for call in respx_mock.calls]
    paths = [call.request.url.path for call in respx_mock.calls]
    assert methods == ["POST", "GET"]
    assert paths == [WORKER, "/local/ubdoc/download.php"]
    body = respx_mock.calls[0].request.content
    assert body == b"job=checkState&id=7&tp=m&pg=ubfile&item=&fid="


async def test_download_ubfile_state_session_expired(respx_mock: respx.MockRouter) -> None:
    respx_mock.post(WORKER).respond(303, headers={"Location": "/login/index.php"})
    download = respx_mock.get("/local/ubdoc/download.php")
    async with CyberCampusClient() as c:
        with pytest.raises(SessionExpiredError):
            await download_ubfile(c, 1)
    assert not download.called


async def test_download_url_redirect_outside_material_blocked(
    respx_mock: respx.MockRouter,
) -> None:
    """리다이렉트 대상에도 pluginfile 허용 규칙을 적용한다(리뷰 L2)."""
    respx_mock.get(url__startswith="https://cyber.gachon.ac.kr/pluginfile.php/1591811/").respond(
        302,
        headers={"Location": "/pluginfile.php/9/assignsubmission_file/submission_files/3/a.pdf"},
    )
    other = respx_mock.get(url__startswith="https://cyber.gachon.ac.kr/pluginfile.php/9/")
    async with CyberCampusClient() as c:
        with pytest.raises(BlockedPathError):
            await download_url(c, FOLDER_URL)
    assert not other.called


async def test_download_url_board_attachment(respx_mock: respx.MockRouter) -> None:
    route = respx_mock.get(url__startswith="https://cyber.gachon.ac.kr/pluginfile.php/1575907/")
    _pdf_response(route)
    async with CyberCampusClient() as c:
        d = await download_url(c, BOARD_URL)
    assert d.content.startswith(b"%PDF-")
    sent = str(route.calls.last.request.url)
    assert "%5B%ED%95%99" in sent  # 이중 인코딩되지 않는다
    assert "%255B" not in sent


def test_check_material_url_adds_forcedownload() -> None:
    url = check_material_url("/pluginfile.php/1/mod_folder/content/0/sub/a.pdf")
    assert url == (
        "https://cyber.gachon.ac.kr/pluginfile.php/1/mod_folder/content/0/sub/a.pdf?forcedownload=1"
    )
    assert check_material_url(FOLDER_URL) == FOLDER_URL


@pytest.mark.parametrize(
    "url",
    [
        "https://cyber.gachon.ac.kr/mod/ubfile/view.php?id=1",
        "https://cyber.gachon.ac.kr/local/ubdoc/download.php?id=1&tp=m&pg=ubfile",
        "https://cyber.gachon.ac.kr/pluginfile.php/9/assignsubmission_file/submission_files/3/a.pdf",
        "https://cyber.gachon.ac.kr/pluginfile.php/9/mod_folder/content/0/../../../../login/logout.php",
        "https://cyber.gachon.ac.kr/pluginfile.php/9/mod_folder/content/0/%2e%2e/x/../../a",
        "https://cyber.gachon.ac.kr/pluginfile.php/9/mod_folder/intro/a.png",
        "https://doc.coursemos.co.kr/pluginfile.php/9/mod_folder/content/0/a.pdf",
        "http://cyber.gachon.ac.kr/pluginfile.php/9/mod_folder/content/0/a.pdf",
        "https://cyber.gachon.ac.kr:8443/pluginfile.php/9/mod_folder/content/0/a.pdf",
        "https://cyber.gachon.ac.kr:abc/pluginfile.php/9/mod_folder/content/0/a.pdf",
    ],
)
async def test_download_url_blocks_other_urls(respx_mock: respx.MockRouter, url: str) -> None:
    async with CyberCampusClient() as c:
        with pytest.raises(BlockedPathError):
            await download_url(c, url)
    assert not respx_mock.calls
