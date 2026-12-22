"""강의자료 원본을 공식 다운로드 경로로만 받는다 (ADR 0001).

- ubfile: `/local/ubdoc/download.php?id={cmid}&tp=m&pg=ubfile`
- folder 파일: `/pluginfile.php/{ctx}/mod_folder/content/…?forcedownload=1`
- 게시판 첨부: `/pluginfile.php/{ctx}/mod_ubboard/attachment/…?forcedownload=1`

ubfile은 받기 전에 학교 뷰어와 같은 상태 조회(`CyberCampusClient.ubfile_download_allowed`,
ADR 0003)로 다운로드 허용 여부를 먼저 확인한다. 허용되지 않았거나, 첨부가 아니거나, HTML이 오면
`DownloadNotAllowedError`를 낸다.
뷰어(doc.coursemos.co.kr) 이미지, OCR, 역분석으로 우회하지 않는다.
"""

from __future__ import annotations

import posixpath
import re
from urllib.parse import unquote, urljoin, urlsplit

import httpx

from gachon_mcp import config
from gachon_mcp.errors import BlockedPathError, DownloadNotAllowedError
from gachon_mcp.http import CyberCampusClient, Download

UBFILE_DOWNLOAD_PATH = "/local/ubdoc/download.php"

# 다른 학생의 제출물(assignsubmission_file 등)이 걸리지 않도록 컴포넌트를 좁게 허용한다.
_ALLOWED_PLUGINFILE_RE = re.compile(
    r"^/pluginfile\.php/\d+/(?:mod_folder/content|mod_ubboard/attachment)/[^/]+/[^/]"
)
_NOT_PLUGINFILE = "강의자료는 폴더 파일이나 게시판 첨부의 pluginfile 링크만 받을 수 있습니다."


def check_material_url(url: str) -> str:
    """허용된 pluginfile URL이면 `forcedownload=1`을 붙인 절대 URL을, 아니면 BlockedPathError."""
    absolute = urljoin(config.BASE_URL + "/", url.strip())
    parts = urlsplit(absolute)
    try:
        port = parts.port
    except ValueError:
        port = -1
    if (
        parts.scheme != "https"
        or (parts.hostname or "").lower() != config.HOST
        or port not in (None, 443)
    ):
        raise BlockedPathError("사이버캠퍼스가 아닌 주소에는 접근하지 않습니다.")
    raw_path = unquote(parts.path)
    norm = posixpath.normpath(raw_path)
    if norm != raw_path or not _ALLOWED_PLUGINFILE_RE.match(norm):
        raise BlockedPathError(_NOT_PLUGINFILE)
    return str(httpx.URL(absolute).copy_set_param("forcedownload", "1"))


def _ensure_attachment(download: Download) -> Download:
    content_type = (download.content_type or "").split(";")[0].strip().lower()
    if content_type in ("text/html", "application/xhtml+xml") or not download.is_attachment:
        raise DownloadNotAllowedError()
    return download


async def download_ubfile(client: CyberCampusClient, cmid: int) -> Download:
    """강의자료(ubfile) 원본을 학교 뷰어의 다운로드 경로로 받는다.

    학교 뷰어가 다운로드를 허용한 자료만 받는다. 허용 신호가 없으면 `download.php`를 부르지 않는다.
    """
    if not await client.ubfile_download_allowed(cmid):
        raise DownloadNotAllowedError()
    try:
        download = await client.get_download(
            UBFILE_DOWNLOAD_PATH, {"id": cmid, "tp": "m", "pg": "ubfile"}
        )
    except BlockedPathError:
        # 다운로드가 꺼진 자료가 외부 뷰어로 리다이렉트하는 경우. 따라가지 않는다.
        raise DownloadNotAllowedError() from None
    return _ensure_attachment(download)


async def download_url(client: CyberCampusClient, url: str) -> Download:
    """폴더 파일이나 게시판 첨부를 pluginfile 링크로 받는다."""
    # 리다이렉트 대상에도 같은 pluginfile 허용 규칙을 적용한다(리뷰 L2).
    download = await client.get_download(check_material_url(url), check=check_material_url)
    return _ensure_attachment(download)
