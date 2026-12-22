"""강의자료 도구 (담당: materials 워커, ADR 0001).

- 공식 다운로드 경로만 쓴다. 다운로드가 꺼진 자료는 우회하지 않고 `allowed=False`로 알린다.
- 사용자가 요청한 자료 한 건만 받는다. 강좌 전체를 받는 도구는 만들지 않는다. VOD는 다루지 않는다.
"""

from __future__ import annotations

import posixpath
import re
from urllib.parse import unquote, urlsplit

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel

from gachon_mcp.errors import DownloadNotAllowedError, GachonError
from gachon_mcp.http import CyberCampusClient
from gachon_mcp.materials import cache
from gachon_mcp.materials.extract import ExtractedDoc, extract_text
from gachon_mcp.materials.fetch import check_material_url, download_ubfile, download_url
from gachon_mcp.parsers.materials import FolderListing, parse_folder, parse_ubfile_view
from gachon_mcp.tools._common import client, gachon_tool

FOLDER_VIEW_PATH = "/mod/folder/view.php"
UBFILE_VIEW_PATH = "/mod/ubfile/view.php"
MIN_MAX_CHARS = 500

NOT_ALLOWED_MESSAGE = (
    "이 자료는 학교 뷰어에서 다운로드가 허용되지 않아 본문을 읽을 수 없습니다. "
    "사이버캠퍼스에서 직접 열어 보세요."
)
_PAGE_LABEL = {"pdf": "페이지", "pptx": "슬라이드"}
_RANGE_RE = re.compile(r"^(\d+)?\s*-\s*(\d+)?$")


class MaterialText(BaseModel):
    allowed: bool
    supported: bool
    name: str | None
    format: str | None
    total_pages: int
    returned_pages: list[int]
    text: str
    truncated: bool
    message: str | None = None


def parse_pages(spec: str | None, total: int) -> list[int]:
    """`"1-5"`, `"3"`, `"2,4-6"`, `"7-"`를 1부터 시작하는 페이지 번호 목록으로 바꾼다."""
    if total <= 0:
        return []
    if spec is None or not spec.strip():
        return list(range(1, total + 1))
    invalid = GachonError(f'pages 형식이 올바르지 않습니다. 예: "1-5", "3". 전체 {total}쪽.')
    result: list[int] = []
    for part in spec.split(","):
        part = part.strip()
        if part.isdigit():
            start = end = int(part)
        else:
            m = _RANGE_RE.match(part)
            if m is None or (m.group(1) is None and m.group(2) is None):
                raise invalid
            start = int(m.group(1)) if m.group(1) else 1
            end = int(m.group(2)) if m.group(2) else total
        if start < 1 or start > end:
            raise invalid
        if start > total:
            raise GachonError(f"요청한 페이지가 없습니다. 이 자료는 전체 {total}쪽입니다.")
        for n in range(start, min(end, total) + 1):
            if n not in result:
                result.append(n)
    return result


def render_pages(
    pages: list[str], selected: list[int], fmt: str, max_chars: int
) -> tuple[str, list[int], int | None]:
    """선택한 페이지를 구분자와 함께 이어 붙이고 max_chars에서 자른다.

    (본문, 돌려준 페이지 번호, 잘렸을 때 이어서 읽을 페이지 번호 또는 None)을 돌려준다.
    잘린 페이지는 돌려준 목록에 들어가고, 이어서 읽을 페이지도 그 페이지다.
    """
    label = _PAGE_LABEL.get(fmt, "부분")
    total = len(pages)
    out: list[str] = []
    returned: list[int] = []
    used = 0
    for n in selected:
        block = f"=== {label} {n}/{total} ===\n{pages[n - 1]}\n"
        if used + len(block) > max_chars:
            remaining = max_chars - used
            if remaining > 0:
                out.append(block[:remaining])
                returned.append(n)
            return "".join(out), returned, n
        out.append(block)
        returned.append(n)
        used += len(block)
    return "".join(out), returned, None


def _url_name(url: str) -> str:
    return posixpath.basename(unquote(urlsplit(url).path)) or "자료"


async def _ubfile_name(c: CyberCampusClient, cmid: int) -> str | None:
    try:
        html = await c.get_html(UBFILE_VIEW_PATH, {"id": cmid})
    except GachonError:
        return None
    return parse_ubfile_view(html).name or None


def register(mcp: MCPServer) -> None:
    """강의자료 도구를 등록한다."""

    @mcp.tool()
    @gachon_tool
    async def get_material_text(
        cmid: int | None = None,
        url: str | None = None,
        pages: str | None = None,
        max_chars: int = 30000,
    ) -> MaterialText:
        """강의자료 한 건을 학교가 허용한 다운로드 경로로 받아 로컬에서 텍스트로 바꿔 돌려준다.

        "1주차 강의자료 요약해줘", "이 PDF에서 OO 설명 찾아줘"처럼 자료의 본문이 필요할 때 쓴다.
        `cmid`와 `url` 중 하나만 넘긴다.

        - cmid: 강좌 화면의 강의자료(ubfile) 활동 id.
        - url: `list_folder` 결과의 파일 `url`이나 `get_notice` 결과의 첨부 링크
          (`pluginfile.php` 링크만 받는다).
        - pages: `"1-5"`, `"3"`, `"2,4-6"`, `"7-"` 같은 범위. 비우면 처음부터.
          PDF는 페이지, PPTX는 슬라이드(발표자 노트 포함), DOCX·TXT·MD는 약 3000자 단위 부분이다.
        - max_chars: 돌려줄 최대 글자 수. 넘으면 잘리고 `truncated`가 true가 되며
          `message`가 이어서 읽을 `pages` 값을 알려 준다.

        다운로드가 꺼진 자료는 오류 대신 `allowed=false`와 안내 문장을 돌려준다(우회하지 않는다).
        HWP, 이미지, zip 같은 형식은 `supported=false`다. 받은 파일과 텍스트는 이 PC의
        캐시에만 7일 동안 둔다.
        """
        if (cmid is None) == (url is None):
            raise GachonError("cmid와 url 중 하나만 넘기세요.")
        if max_chars < MIN_MAX_CHARS:
            raise GachonError(f"max_chars는 {MIN_MAX_CHARS} 이상이어야 합니다.")

        if url is not None:
            source_url = check_material_url(url)
            key = cache.url_key(source_url)
        else:
            assert cmid is not None
            source_url = None
            key = cache.ubfile_key(cmid)

        item = cache.load(key)
        if item is None:
            async with client() as c:
                try:
                    if source_url is not None:
                        download = await download_url(c, source_url)
                    else:
                        assert cmid is not None
                        download = await download_ubfile(c, cmid)
                except DownloadNotAllowedError:
                    name = await _ubfile_name(c, cmid) if cmid is not None else None
                    return MaterialText(
                        allowed=False,
                        supported=False,
                        name=name or (_url_name(source_url) if source_url else None),
                        format=None,
                        total_pages=0,
                        returned_pages=[],
                        text="",
                        truncated=False,
                        message=NOT_ALLOWED_MESSAGE,
                    )
            name = download.filename or (
                _url_name(source_url) if source_url else f"강의자료 {cmid}"
            )
            extracted = extract_text(download.content, download.filename, download.content_type)
            if isinstance(extracted, ExtractedDoc):
                item = cache.CachedMaterial(
                    name=name, format=extracted.format, supported=True, pages=extracted.pages
                )
            else:
                item = cache.CachedMaterial(
                    name=name,
                    format=extracted.format,
                    supported=False,
                    pages=[],
                    reason=extracted.reason,
                )
            cache.save(key, download.content, item)

        if not item.supported:
            return MaterialText(
                allowed=True,
                supported=False,
                name=item.name,
                format=item.format,
                total_pages=0,
                returned_pages=[],
                text="",
                truncated=False,
                message=item.reason,
            )

        total = len(item.pages)
        selected = parse_pages(pages, total)
        text, returned, next_page = render_pages(item.pages, selected, item.format, max_chars)
        truncated = next_page is not None
        message: str | None = None
        if next_page is not None:
            message = (
                f"max_chars({max_chars})에서 잘렸습니다. "
                f'이어서 읽으려면 pages="{next_page}-"로 다시 호출하세요.'
            )
        return MaterialText(
            allowed=True,
            supported=True,
            name=item.name,
            format=item.format,
            total_pages=total,
            returned_pages=returned,
            text=text,
            truncated=truncated,
            message=message,
        )

    @mcp.tool()
    @gachon_tool
    async def list_folder(cmid: int) -> FolderListing:
        """강좌의 폴더(folder) 활동 안에 있는 파일 목록을 가져온다(하위 폴더 경로 포함).

        강좌 화면에서 폴더로 묶인 강의자료의 본문을 읽기 전에 쓴다. 각 파일의 `url`을
        `get_material_text(url=...)`에 넘기면 그 파일 한 건의 텍스트를 읽을 수 있다.
        파일을 내려받지는 않는다.

        - cmid: 폴더 활동 id(강좌 화면의 `mod/folder/view.php?id=` 값).
        """
        async with client() as c:
            html = await c.get_html(FOLDER_VIEW_PATH, {"id": cmid})
        listing = parse_folder(html)
        if listing.cmid is None:
            listing.cmid = cmid
        return listing
