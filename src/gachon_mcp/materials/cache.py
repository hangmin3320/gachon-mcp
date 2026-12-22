"""강의자료 로컬 캐시 (ADR 0001 결정 4).

- 위치: `config.cache_dir() / "materials"`. 저장소나 외부 서버에는 두지 않는다.
- 키: `ubfile:{cmid}` 또는 `url:{정규화한 URL}`의 SHA-256. 파일명에는 해시만 쓴다
  (자료 이름, 강좌, 사용자 정보가 파일명에 드러나지 않는다).
- `<해시>.json`(이름, 형식, 추출 텍스트)만 둔다. 원본 바이트는 저장하지 않는다(데이터 최소화).
  예전 버전이 남긴 `<해시>.bin`은 청소할 때 지운다.
- TTL은 7일이다. `load`·`save` 때 하루에 한 번 디렉터리를 훑어 만료 파일을 지운다
  (`cache_dir()/.materials_last_sweep` 표시 파일의 수정 시각으로 판단한다).
- 디렉터리 권한은 0700, 파일 권한은 0600이다.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import time
from pathlib import Path

import httpx
from pydantic import BaseModel, ValidationError

from gachon_mcp import config

TTL_S = 7 * 24 * 60 * 60
SWEEP_INTERVAL_S = 24 * 60 * 60
SUBDIR = "materials"
SWEEP_MARKER = ".materials_last_sweep"  # cache_dir() 바로 아래에 둔다


class CachedMaterial(BaseModel):
    name: str
    format: str
    supported: bool
    pages: list[str]
    reason: str | None = None


def _dir(create: bool = True) -> Path:
    path = config.cache_dir() / SUBDIR
    if create:
        path.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError):
            path.chmod(0o700)
    return path


def ubfile_key(cmid: int) -> str:
    return hashlib.sha256(f"ubfile:{cmid}".encode()).hexdigest()


def url_key(url: str) -> str:
    """같은 파일이 쿼리 순서만 달라도 같은 키가 되도록 정규화한다."""
    u = httpx.URL(url)
    params = sorted(u.params.multi_items())
    normalized = str(u.copy_with(params=params, fragment=None))
    return hashlib.sha256(f"url:{normalized}".encode()).hexdigest()


def _fresh(path: Path) -> bool:
    try:
        return time.time() - path.stat().st_mtime < TTL_S
    except OSError:
        return False


def load(key: str) -> CachedMaterial | None:
    """TTL 안의 캐시가 있으면 돌려준다. 만료되었거나 깨졌으면 지우고 None."""
    d = _dir()
    _maybe_sweep(d)
    meta = d / f"{key}.json"
    if not meta.exists():
        return None
    if not _fresh(meta):
        _remove(key)
        return None
    try:
        return CachedMaterial.model_validate_json(meta.read_bytes())
    except (OSError, ValidationError):
        _remove(key)
        return None


def save(key: str, raw: bytes | None, material: CachedMaterial) -> None:
    """추출 결과만 저장한다. `raw`는 호출부 호환을 위해 받기만 하고 저장하지 않는다."""
    del raw
    d = _dir()
    _maybe_sweep(d)
    with contextlib.suppress(OSError):
        (d / f"{key}.bin").unlink()
    _write(d / f"{key}.json", json.dumps(material.model_dump(), ensure_ascii=False).encode())


def _write(path: Path, data: bytes) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
    tmp.replace(path)


def _maybe_sweep(d: Path) -> None:
    """마지막 청소에서 하루가 지났으면 만료된 파일과 남은 `.bin`을 지운다."""
    marker = d.parent / SWEEP_MARKER
    try:
        if time.time() - marker.stat().st_mtime < SWEEP_INTERVAL_S:
            return
    except OSError:
        pass
    sweep(d)
    with contextlib.suppress(OSError):
        _write(marker, b"")


def sweep(d: Path | None = None) -> int:
    """만료된 `.json`, 예전 버전의 `.bin`, 오래된 `.tmp`를 지우고 지운 파일 수를 돌려준다."""
    d = d if d is not None else _dir(create=False)
    if not d.is_dir():
        return 0
    removed = 0
    for path in d.iterdir():
        if not path.is_file():
            continue
        if path.suffix == ".bin" or not _fresh(path):
            try:
                path.unlink()
            except OSError:
                continue
            removed += 1
    return removed


def _remove(key: str) -> None:
    for suffix in (".bin", ".json"):
        with contextlib.suppress(OSError):
            (_dir(create=False) / f"{key}{suffix}").unlink()


def clear() -> int:
    """캐시 파일을 모두 지우고 지운 파일 수를 돌려준다."""
    d = _dir(create=False)
    if not d.is_dir():
        return 0
    removed = 0
    for path in d.iterdir():
        if path.is_file():
            try:
                path.unlink()
            except OSError:
                continue
            removed += 1
    return removed
