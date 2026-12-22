"""강의자료 다운로드·텍스트 변환·로컬 캐시 (담당: B5 materials 워커, ADR 0001)."""

from __future__ import annotations


def clear_cache() -> int:
    """강의자료 캐시(원본과 추출 텍스트)를 지우고 지운 파일 수를 돌려준다."""
    from gachon_mcp.materials import cache

    return cache.clear()
