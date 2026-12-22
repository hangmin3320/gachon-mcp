"""강의자료 파서 (담당: materials 워커).

담당 페이지:
- `/mod/ubfile/view.php?id={cmid}`: 자료 이름과 크기. 원본은 뷰어가 아니라
  `/local/ubdoc/download.php?id={cmid}&tp=m&pg=ubfile`로 받는다(ADR 0001).
- `/mod/folder/view.php?id={cmid}`: 폴더 파일 트리.
  파일 링크는 `/pluginfile.php/{contextId}/mod_folder/content/{rev}/{하위경로}/{파일명}`
  (`?forcedownload=1`).

폴더 트리는 서버가 `ul/li`로 그리고 브라우저의 YUI TreeView가 `ygtv*` 표로 바꾼다.
어느 쪽이 와도 동작하도록 트리 마크업 대신 pluginfile 링크와 URL 경로로 판정한다.
"""

from __future__ import annotations

import re
from urllib.parse import unquote, urlsplit

from pydantic import BaseModel
from selectolax.lexbor import LexborHTMLParser, LexborNode

from gachon_mcp.parsers._base import abs_url, parse, query_int, text

_CMID_CLASS_RE = re.compile(r"(?:^|\s)cmid-(\d+)(?:\s|$)")
_FOLDER_CONTENT_RE = re.compile(r"^/pluginfile\.php/\d+/mod_folder/content/[^/]+/(?P<rest>.+)$")
_SIZE_RE = re.compile(r"\d+(?:[.,]\d+)?\s*(?:[KMGT]?B|bytes?)\b", re.IGNORECASE)


class MaterialFile(BaseModel):
    """폴더 안의 파일 한 개. `url`을 `get_material_text(url=...)`에 넘긴다."""

    name: str
    url: str
    path: str  # 폴더 안 위치. 최상위는 "/", 하위 폴더는 "/sub/dir/"


class FolderListing(BaseModel):
    cmid: int | None
    name: str
    intro: str
    files: list[MaterialFile]


class UbfileInfo(BaseModel):
    cmid: int | None
    name: str
    size: str | None


def _body_cmid(tree: LexborHTMLParser) -> int | None:
    body = tree.css_first("body")
    if body is None:
        return None
    m = _CMID_CLASS_RE.search(body.attributes.get("class") or "")
    return int(m.group(1)) if m else None


def _main(tree: LexborHTMLParser) -> LexborNode | None:
    return tree.css_first("#region-main") or tree.body


def _folder_path(url: str) -> tuple[str, str] | None:
    """folder 파일 URL에서 (폴더 안 경로, 파일명)을 꺼낸다. folder 파일이 아니면 None."""
    m = _FOLDER_CONTENT_RE.match(urlsplit(url).path)
    if m is None:
        return None
    parts = [unquote(p) for p in m.group("rest").split("/") if p]
    if not parts:
        return None
    dirs = parts[:-1]
    path = "/" + "".join(f"{d}/" for d in dirs)
    return path, parts[-1]


def parse_folder(html: str) -> FolderListing:
    """폴더(`mod/folder`) 화면에서 소개문과 파일 목록(하위 폴더 경로 포함)을 꺼낸다."""
    tree = parse(html)
    main = _main(tree)
    name = text(main.css_first("h2")) if main is not None else ""
    intro = text(tree.css_first("#intro"))

    files: list[MaterialFile] = []
    seen: set[str] = set()
    for a in tree.css('a[href*="/pluginfile.php/"]'):
        url = abs_url(a.attributes.get("href") or "")
        found = _folder_path(url)
        if found is None or url in seen:
            continue
        seen.add(url)
        path, url_name = found
        file_name = text(a.css_first(".fp-filename")) or text(a) or url_name
        files.append(MaterialFile(name=file_name, url=url, path=path))
    return FolderListing(cmid=_body_cmid(tree), name=name, intro=intro, files=files)


def parse_ubfile_view(html: str) -> UbfileInfo:
    """강의자료(`mod/ubfile`) 화면에서 자료 이름과 크기를 꺼낸다."""
    tree = parse(html)
    main = _main(tree)
    heading = tree.css_first("#resourceheading") or (
        main.css_first("h2") if main is not None else None
    )
    size: str | None = None
    details = tree.css_first(".resourcedetails")
    if details is not None:
        m = _SIZE_RE.search(text(details))
        size = m.group(0).replace(" ", "") if m else None

    cmid = _body_cmid(tree)
    if cmid is None:
        viewer = tree.css_first('a[href*="/mod/ubfile/viewer.php"]')
        if viewer is not None:
            cmid = query_int(viewer.attributes.get("href") or "", "id")
    return UbfileInfo(cmid=cmid, name=text(heading), size=size)
