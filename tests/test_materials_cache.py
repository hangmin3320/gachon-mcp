"""강의자료 캐시와 `logout` 캐시 삭제 테스트. 더미 값만 쓴다."""

from __future__ import annotations

import os
import stat
import time
from pathlib import Path

import pytest

from gachon_mcp import cli, materials
from gachon_mcp.auth import store
from gachon_mcp.materials import cache

FOLDER_URL = (
    "https://cyber.gachon.ac.kr/pluginfile.php/1591811/mod_folder/content/0/a.pdf?forcedownload=1"
)


def _item(name: str = "a.pdf") -> cache.CachedMaterial:
    return cache.CachedMaterial(name=name, format="pdf", supported=True, pages=["p1"])


def _age(path: Path, seconds: float) -> None:
    t = time.time() - seconds
    os.utime(path, (t, t))


def _mdir(tmp_path: Path) -> Path:
    return tmp_path / cache.SUBDIR


def test_cache_roundtrip_and_clear(tmp_path: Path) -> None:
    key = cache.ubfile_key(5)
    assert cache.load(key) is None
    item = _item()
    cache.save(key, b"%PDF-raw", item)
    assert cache.load(key) == item
    files = sorted(p.name for p in _mdir(tmp_path).iterdir())
    assert files == [f"{key}.json"]  # 원본 .bin은 저장하지 않는다
    assert all("a.pdf" not in name for name in files)
    assert materials.clear_cache() == 1
    assert cache.load(key) is None
    assert materials.clear_cache() == 0


def test_cache_does_not_store_raw_bytes(tmp_path: Path) -> None:
    key = cache.ubfile_key(6)
    cache.save(key, b"raw-material-bytes", _item())
    for path in tmp_path.rglob("*"):
        if path.is_file():
            assert b"raw-material-bytes" not in path.read_bytes()


def test_cache_expires(tmp_path: Path) -> None:
    key = cache.url_key(FOLDER_URL)
    cache.save(key, None, _item("a"))
    for p in _mdir(tmp_path).iterdir():
        _age(p, cache.TTL_S + 10)
    assert cache.load(key) is None
    assert list(_mdir(tmp_path).iterdir()) == []


def test_cache_permissions(tmp_path: Path) -> None:
    key = cache.ubfile_key(7)
    cache.save(key, None, _item())
    assert stat.S_IMODE(_mdir(tmp_path).stat().st_mode) == 0o700
    assert stat.S_IMODE((_mdir(tmp_path) / f"{key}.json").stat().st_mode) == 0o600
    marker = tmp_path / cache.SWEEP_MARKER
    assert stat.S_IMODE(marker.stat().st_mode) == 0o600


def test_save_sweeps_expired_and_legacy_bin(tmp_path: Path) -> None:
    d = _mdir(tmp_path)
    d.mkdir()
    old_key, fresh_key, new_key = (cache.ubfile_key(i) for i in (1, 2, 3))
    (d / f"{old_key}.json").write_text(_item().model_dump_json())
    _age(d / f"{old_key}.json", cache.TTL_S + 10)
    (d / f"{fresh_key}.json").write_text(_item().model_dump_json())
    (d / f"{fresh_key}.bin").write_bytes(b"legacy")  # 예전 버전이 남긴 원본

    cache.save(new_key, None, _item())

    assert sorted(p.name for p in d.iterdir()) == sorted([f"{fresh_key}.json", f"{new_key}.json"])
    assert cache.load(fresh_key) == _item()


def test_load_sweeps_other_expired_entries(tmp_path: Path) -> None:
    d = _mdir(tmp_path)
    d.mkdir()
    old_key = cache.ubfile_key(1)
    (d / f"{old_key}.json").write_text(_item().model_dump_json())
    _age(d / f"{old_key}.json", cache.TTL_S + 10)

    assert cache.load(cache.ubfile_key(99)) is None
    assert list(d.iterdir()) == []


def test_sweep_runs_at_most_once_per_interval(tmp_path: Path) -> None:
    cache.save(cache.ubfile_key(1), None, _item())  # 첫 청소, 표시 파일 생성
    d = _mdir(tmp_path)
    stale = d / f"{cache.ubfile_key(2)}.json"
    stale.write_text(_item().model_dump_json())
    _age(stale, cache.TTL_S + 10)

    cache.load(cache.ubfile_key(1))
    assert stale.exists()  # 하루가 지나지 않아 다시 훑지 않는다

    _age(tmp_path / cache.SWEEP_MARKER, cache.SWEEP_INTERVAL_S + 10)
    cache.load(cache.ubfile_key(1))
    assert not stale.exists()


def test_url_key_ignores_query_order() -> None:
    a = cache.url_key("https://cyber.gachon.ac.kr/pluginfile.php/1/x?b=2&a=1")
    b = cache.url_key("https://cyber.gachon.ac.kr/pluginfile.php/1/x?a=1&b=2")
    assert a == b
    assert a != cache.ubfile_key(1)


def test_clear_cache_without_dir() -> None:
    assert materials.clear_cache() == 0


def test_logout_clears_material_cache(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    store.save_session("test-cookie")
    key = cache.ubfile_key(8)
    cache.save(key, None, _item())

    assert cli.main(["logout"]) == 0

    assert store.load_session() is None
    assert cache.load(key) is None
    assert list(_mdir(tmp_path).glob("*.json")) == []
    out = capsys.readouterr().out
    assert "강의자료 캐시" in out
