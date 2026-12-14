"""전역 설정 상수 (계약 파일: 오케스트레이터 승인 없이 바꾸지 않는다)."""

from __future__ import annotations

import os
from pathlib import Path
from zoneinfo import ZoneInfo

import platformdirs

from gachon_mcp import __version__

BASE_URL = "https://cyber.gachon.ac.kr"
HOST = "cyber.gachon.ac.kr"

_MIN_INTERVAL_FLOOR_S = 0.5
_DEFAULT_MIN_INTERVAL_S = 1.0


def _min_interval_from_env() -> float:
    """`GACHON_MCP_MIN_INTERVAL`로 덮어쓴다. 0.5초 밑으로는 내려가지 않는다."""
    raw = os.environ.get("GACHON_MCP_MIN_INTERVAL")
    if not raw:
        return _DEFAULT_MIN_INTERVAL_S
    try:
        value = float(raw)
    except ValueError:
        return _DEFAULT_MIN_INTERVAL_S
    if value != value:  # NaN
        return _DEFAULT_MIN_INTERVAL_S
    return max(value, _MIN_INTERVAL_FLOOR_S)


MIN_INTERVAL_S = _min_interval_from_env()  # 요청 사이 최소 간격
MAX_CONCURRENCY = 1
TIMEOUT_S = 20.0
MAX_DOWNLOAD_BYTES = 50 * 1024 * 1024
USER_AGENT = f"gachon-mcp/{__version__}"  # 개인정보 넣지 않음
TZ = ZoneInfo("Asia/Seoul")


def cache_dir() -> Path:
    """OS 사용자 캐시 디렉터리. 없으면 만든다."""
    path = Path(platformdirs.user_cache_dir("gachon-mcp"))
    path.mkdir(parents=True, exist_ok=True)
    return path
