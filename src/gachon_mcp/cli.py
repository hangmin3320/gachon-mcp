"""명령줄 진입점: `gachon-mcp [serve|login|logout|status|cache clear]`."""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Sequence

NOT_IMPLEMENTED_EXIT = 2


def _serve() -> int:
    from gachon_mcp import server

    server.run()
    return 0


def _login() -> int:
    from gachon_mcp.auth import browser_login

    result = asyncio.run(browser_login.interactive_login())
    print(result.message, file=sys.stdout if result.ok else sys.stderr)
    return 0 if result.ok else 1


def _logout() -> int:
    from gachon_mcp import materials
    from gachon_mcp.auth import store

    store.clear()
    removed = materials.clear_cache()
    print(f"키체인에서 세션과 iCal URL을 지우고, 강의자료 캐시 파일 {removed}개를 지웠습니다.")
    return 0


def _status() -> int:
    from gachon_mcp.auth import store

    def mark(saved: bool) -> str:
        return "저장됨" if saved else "없음"

    print(f"세션: {mark(store.load_session() is not None)}")
    print(f"iCal URL: {mark(store.load_ical_url() is not None)}")
    return 0


def _cache_clear() -> int:
    from gachon_mcp import materials

    removed = materials.clear_cache()
    print(f"캐시 파일 {removed}개를 지웠습니다.")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gachon-mcp",
        description="가천대학교 사이버캠퍼스 비공식 로컬 MCP 서버 (읽기 전용)",
    )
    sub = parser.add_subparsers(dest="command")
    sub.add_parser("serve", help="stdio MCP 서버 실행 (기본값)")
    sub.add_parser("login", help="브라우저에서 직접 로그인하고 세션을 키체인에 저장")
    sub.add_parser("logout", help="키체인에서 세션과 iCal URL 삭제, 강의자료 캐시 삭제")
    sub.add_parser("status", help="세션과 iCal URL 저장 여부 표시 (값은 출력하지 않음)")
    cache = sub.add_parser("cache", help="강의자료 로컬 캐시 관리")
    cache_sub = cache.add_subparsers(dest="cache_command", required=True)
    cache_sub.add_parser("clear", help="캐시 삭제")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    handlers = {
        None: _serve,
        "serve": _serve,
        "login": _login,
        "logout": _logout,
        "status": _status,
        "cache": _cache_clear,
    }
    try:
        return handlers[args.command]()
    except NotImplementedError:
        print("아직 구현되지 않았습니다.", file=sys.stderr)
        return NOT_IMPLEMENTED_EXIT
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
