"""DOCX·PPTX 압축 폭탄 방어 테스트. 작은 가짜 ZIP만 쓴다."""

from __future__ import annotations

import io
import zipfile

import pytest

from gachon_mcp.errors import GachonError
from gachon_mcp.materials import extract
from gachon_mcp.materials.extract import ArchiveTooLargeError, extract_text

DOCX_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _zip(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


@pytest.mark.parametrize("filename", ["a.docx", "a.pptx"])
def test_rejects_large_unzipped_size(monkeypatch: pytest.MonkeyPatch, filename: str) -> None:
    monkeypatch.setattr(extract, "MAX_UNZIPPED_BYTES", 1000)
    data = _zip({"word/document.xml": b"a" * 2000})
    with pytest.raises(ArchiveTooLargeError) as exc:
        extract_text(data, filename, None)
    assert "너무" in exc.value.user_message


@pytest.mark.parametrize("filename", ["a.docx", "a.pptx"])
def test_rejects_too_many_entries(monkeypatch: pytest.MonkeyPatch, filename: str) -> None:
    monkeypatch.setattr(extract, "MAX_ZIP_ENTRIES", 3)
    data = _zip({f"ppt/slide{i}.xml": b"x" for i in range(5)})
    with pytest.raises(ArchiveTooLargeError):
        extract_text(data, filename, None)


def test_detected_by_magic_bytes_is_also_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(extract, "MAX_UNZIPPED_BYTES", 1000)
    data = _zip({"word/document.xml": b"a" * 2000})
    with pytest.raises(ArchiveTooLargeError):
        extract_text(data, None, None)  # 확장자 없이 ZIP 내용으로 DOCX 판정


def test_under_limits_passes_to_parser(monkeypatch: pytest.MonkeyPatch) -> None:
    """상한 안이면 검사를 통과하고, 가짜 DOCX라 파서에서 기존 추출 실패로 끝난다."""
    data = _zip({"word/document.xml": b"a" * 10})
    with pytest.raises(GachonError) as exc:
        extract_text(data, "a.docx", DOCX_CT)
    assert not isinstance(exc.value, ArchiveTooLargeError)
    assert "텍스트로 바꾸지 못했습니다" in exc.value.user_message


@pytest.mark.parametrize("filename", ["a.docx", "a.pptx"])
def test_bad_zip_uses_existing_failure(filename: str) -> None:
    with pytest.raises(GachonError) as exc:
        extract_text(b"PK\x03\x04not-a-zip", filename, None)
    assert not isinstance(exc.value, ArchiveTooLargeError)
    assert "텍스트로 바꾸지 못했습니다" in exc.value.user_message
