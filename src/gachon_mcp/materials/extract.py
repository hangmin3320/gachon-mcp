"""받은 자료를 로컬에서 텍스트로 바꾼다 (ADR 0001 결정 4).

- PDF: pypdfium2, 페이지마다 한 덩어리
- PPTX: python-pptx, 슬라이드마다 한 덩어리(본문 + 발표자 노트)
- DOCX: python-docx, 문단과 표. 페이지 정보가 없으므로 약 `CHUNK_CHARS`자 단위로 나눈다.
- TXT, MD: 그대로 쓰고 DOCX처럼 나눈다.
- 그 밖(HWP, 이미지, zip 등): `UnsupportedFormat`을 돌려준다.
- DOCX·PPTX는 파싱하기 전에 압축을 풀었을 때의 총량과 항목 수를 검사한다(압축 폭탄 방어).
"""

from __future__ import annotations

import io
import posixpath
import zipfile
from collections.abc import Iterable
from typing import Any, Literal

from pydantic import BaseModel

from gachon_mcp.errors import GachonError

Format = Literal["pdf", "pptx", "docx", "txt", "md"]
CHUNK_CHARS = 3000
MAX_UNZIPPED_BYTES = 200 * 1024 * 1024
MAX_ZIP_ENTRIES = 10_000

_EXT_FORMATS: dict[str, Format] = {
    ".pdf": "pdf",
    ".pptx": "pptx",
    ".docx": "docx",
    ".txt": "txt",
    ".md": "md",
    ".markdown": "md",
}
_MIME_FORMATS: dict[str, Format] = {
    "application/pdf": "pdf",
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": "pptx",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": "docx",
    "text/plain": "txt",
    "text/markdown": "md",
}


class ArchiveTooLargeError(GachonError):
    default_message = "압축을 풀면 너무 크거나 항목이 너무 많은 파일이라 읽지 않습니다."


class ExtractedDoc(BaseModel):
    format: Format
    pages: list[str]


class UnsupportedFormat(BaseModel):
    format: str  # 확장자(소문자, 점 없음) 또는 "unknown"
    reason: str


def _ext(filename: str | None) -> str:
    return posixpath.splitext((filename or "").lower())[1]


def detect_format(data: bytes, filename: str | None, content_type: str | None) -> Format | None:
    """확장자 → Content-Type → 매직 바이트 순으로 형식을 정한다."""
    by_ext = _EXT_FORMATS.get(_ext(filename))
    if by_ext:
        return by_ext
    if _ext(filename):
        return None  # .hwp, .zip처럼 지원하지 않는 확장자가 분명하면 추측하지 않는다
    mime = (content_type or "").split(";")[0].strip().lower()
    if mime in _MIME_FORMATS:
        return _MIME_FORMATS[mime]
    if data.startswith(b"%PDF-"):
        return "pdf"
    if data.startswith(b"PK"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                names = zf.namelist()
        except zipfile.BadZipFile:
            return None
        if any(n.startswith("ppt/") for n in names):
            return "pptx"
        if any(n.startswith("word/") for n in names):
            return "docx"
    return None


def chunk_text(paragraphs: Iterable[str], size: int = CHUNK_CHARS) -> list[str]:
    """문단 경계에서 약 size자 단위로 묶는다. 한 문단이 size보다 길면 그 문단을 자른다."""
    chunks: list[str] = []
    current: list[str] = []
    length = 0
    for para in paragraphs:
        while len(para) > size:
            if current:
                chunks.append("\n".join(current))
                current, length = [], 0
            chunks.append(para[:size])
            para = para[size:]
        if current and length + len(para) + 1 > size:
            chunks.append("\n".join(current))
            current, length = [], 0
        current.append(para)
        length += len(para) + 1
    if current and any(p.strip() for p in current):
        chunks.append("\n".join(current))
    return chunks or [""]


def _clean(s: str) -> str:
    return s.replace("\r\n", "\n").replace("\r", "\n").strip()


def _check_zip(data: bytes) -> None:
    """선언된 압축 해제 크기 합계와 항목 수가 상한을 넘으면 거부한다.

    올바른 ZIP이 아니면 `zipfile.BadZipFile`이 그대로 올라가 추출 실패로 처리된다.
    """
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        infos = zf.infolist()
    if len(infos) > MAX_ZIP_ENTRIES:
        raise ArchiveTooLargeError()
    if sum(i.file_size for i in infos) > MAX_UNZIPPED_BYTES:
        raise ArchiveTooLargeError()


def _pdf_pages(data: bytes) -> list[str]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    try:
        pages: list[str] = []
        for i in range(len(pdf)):
            page = pdf[i]
            textpage = page.get_textpage()
            try:
                pages.append(_clean(textpage.get_text_bounded()))
            finally:
                textpage.close()
                page.close()
        return pages
    finally:
        pdf.close()


def _shape_texts(shapes: Iterable[Any]) -> list[str]:
    out: list[str] = []
    for shape in shapes:
        if getattr(shape, "has_text_frame", False) and shape.has_text_frame:
            t = _clean(shape.text_frame.text)
            if t:
                out.append(t)
        if getattr(shape, "has_table", False) and shape.has_table:
            for row in shape.table.rows:
                cells = [_clean(c.text) for c in row.cells]
                if any(cells):
                    out.append(" | ".join(cells))
        if hasattr(shape, "shapes"):  # 그룹 도형
            out.extend(_shape_texts(shape.shapes))
    return out


def _pptx_pages(data: bytes) -> list[str]:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    pages: list[str] = []
    for slide in prs.slides:
        parts = _shape_texts(slide.shapes)
        if slide.has_notes_slide:
            notes_frame = slide.notes_slide.notes_text_frame
            notes = _clean(notes_frame.text) if notes_frame is not None else ""
            if notes:
                parts.append(f"[노트]\n{notes}")
        pages.append("\n".join(parts))
    return pages


def _docx_paragraphs(data: bytes) -> list[str]:
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    doc = Document(io.BytesIO(data))
    out: list[str] = []
    for block in doc.iter_inner_content():
        if isinstance(block, Paragraph):
            t = _clean(block.text)
            if t:
                out.append(t)
        elif isinstance(block, Table):
            for row in block.rows:
                cells = [_clean(c.text) for c in row.cells]
                if any(cells):
                    out.append(" | ".join(cells))
    return out


def _decode_text(data: bytes) -> str:
    for encoding in ("utf-8-sig", "cp949"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def extract_text(
    data: bytes, filename: str | None, content_type: str | None
) -> ExtractedDoc | UnsupportedFormat:
    """원본 바이트를 페이지(또는 분량 단위) 텍스트 목록으로 바꾼다."""
    fmt = detect_format(data, filename, content_type)
    if fmt is None:
        ext = _ext(filename).lstrip(".") or "unknown"
        return UnsupportedFormat(
            format=ext,
            reason="이 형식은 텍스트로 바꿀 수 없습니다. 지원 형식: PDF, PPTX, DOCX, TXT, MD.",
        )
    try:
        if fmt == "pdf":
            pages = _pdf_pages(data)
        elif fmt == "pptx":
            _check_zip(data)
            pages = _pptx_pages(data)
        elif fmt == "docx":
            _check_zip(data)
            pages = chunk_text(_docx_paragraphs(data))
        else:
            pages = chunk_text(_clean(_decode_text(data)).split("\n"))
    except GachonError:
        raise
    except Exception:  # 손상·암호화된 파일. 라이브러리 예외 세부는 넘기지 않는다.
        raise GachonError(
            "파일을 텍스트로 바꾸지 못했습니다. 손상되었거나 암호가 걸린 파일일 수 있습니다."
        ) from None
    return ExtractedDoc(format=fmt, pages=pages)
