from __future__ import annotations

from collections.abc import Callable

from gachon_mcp.parsers.materials import parse_folder, parse_ubfile_view

Load = Callable[[str], str]


def test_parse_folder_fixture(load_fixture: Load) -> None:
    listing = parse_folder(load_fixture("materials/folder.html"))
    assert listing.cmid == 1215158
    assert listing.name == "Lecture for Sep. 08 & 10"
    assert "logistic regression" in listing.intro
    assert [f.name for f in listing.files] == [
        "Machine-Learning-module-2-2-logistic-regression_0908.pdf",
        "Machine-Learning-module-2-3-SVM_0910.pdf",
        "Machine-Learning-module-2-4-multiclass_0910.pdf",
    ]
    assert all(f.path == "/" for f in listing.files)
    first = listing.files[0].url
    assert first.startswith(
        "https://cyber.gachon.ac.kr/pluginfile.php/1591811/mod_folder/content/0/"
    )
    assert first.endswith("?forcedownload=1")


def test_parse_folder_server_markup_with_subfolders() -> None:
    """JS가 돌기 전 서버 마크업(ul/li)과 하위 폴더, 퍼센트 인코딩된 이름."""
    base = "https://cyber.gachon.ac.kr/pluginfile.php/42/mod_folder/content/0"
    sub = "1%EC%A3%BC%EC%B0%A8/%EC%8A%AC%EB%9D%BC%EC%9D%B4%EB%93%9C.pptx"
    html = f"""
    <html><body class="path-mod-folder cmid-77"><div id="region-main">
    <h2>자료 폴더</h2><div id="intro"><p>설명</p></div>
    <div class="foldertree"><div id="folder_tree0" class="filemanager"><ul><li>
      <div class="fp-filename-icon"><span class="fp-filename"></span></div>
      <ul>
        <li><span class="fp-filename-icon"><a href="{base}/a.pdf?forcedownload=1">
          <span class="fp-filename">a.pdf</span></a></span></li>
        <li><div class="fp-filename-icon"><span class="fp-filename">1주차</span></div>
          <ul><li><span class="fp-filename-icon">
            <a href="{base}/{sub}?forcedownload=1">
            <span class="fp-filename">슬라이드.pptx</span></a></span></li></ul>
        </li>
      </ul>
    </li></ul></div></div>
    <a href="/mod/folder/download_folder.php?id=77">Download folder</a>
    <a href="https://cyber.gachon.ac.kr/pluginfile.php/42/mod_folder/intro/x.png">intro img</a>
    </div></body></html>
    """
    listing = parse_folder(html)
    assert listing.cmid == 77
    assert listing.intro == "설명"
    assert [(f.name, f.path) for f in listing.files] == [
        ("a.pdf", "/"),
        ("슬라이드.pptx", "/1주차/"),
    ]


def test_parse_folder_empty() -> None:
    listing = parse_folder('<html><body><div id="region-main"><h2>x</h2></div></body></html>')
    assert listing.cmid is None
    assert listing.files == []


def test_parse_ubfile_view_fixture(load_fixture: Load) -> None:
    info = parse_ubfile_view(load_fixture("materials/ubfile_view.html"))
    assert info.cmid == 1208171
    assert info.name == "00과목 소개"
    assert info.size == "815.3KB"


def test_parse_ubfile_view_cmid_from_viewer_link() -> None:
    html = """<html><body class="path-mod-ubfile"><div id="region-main">
    <h2 id="resourceheading">Syllabus</h2>
    <a href="https://cyber.gachon.ac.kr/mod/ubfile/viewer.php?id=55">Open</a>
    </div></body></html>"""
    info = parse_ubfile_view(html)
    assert info.cmid == 55
    assert info.name == "Syllabus"
    assert info.size is None
