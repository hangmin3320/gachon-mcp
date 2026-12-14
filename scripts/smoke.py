#!/usr/bin/env python3
"""실사이트 스모크 테스트 (CI 제외, 오케스트레이터·개발자 전용).

`uv run gachon-mcp login`으로 로그인한 뒤 실행한다. 등록된 MCP 도구를 실제
사이버캠퍼스에 한 번씩 호출하고, 결과 전체는 `.private/smoke/<도구>.json`에만 저장한다.
화면에는 한 줄 요약만 출력한다.

개인정보 검사:
- `.private/anonymize.json`의 `literals`(본인 실명·학번 등 실제 값)가 도구 출력에 나오면
  개수만 알린다.
- 휴대폰 번호, IPv4 패턴도 센다.

요청 간격 제한(config.MIN_INTERVAL_S)은 http 계층이 그대로 지킨다.

사용법:
    uv run python scripts/smoke.py [--course COURSE_ID] [--only tool1,tool2]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
from pathlib import Path
from typing import Any

from gachon_mcp.server import build_server

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / ".private" / "smoke"
LITERALS = ROOT / ".private" / "anonymize.json"
PHONE = re.compile(r"\b01[016789][- .]?\d{3,4}[- .]?\d{4}\b")
IPV4 = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")


def _literals() -> list[str]:
    if not LITERALS.exists():
        return []
    data = json.loads(LITERALS.read_text(encoding="utf-8"))
    return [k for k in data.get("literals", {}) if len(k) >= 3]


def _payload(result: Any) -> tuple[bool, Any]:
    is_error = bool(getattr(result, "isError", False) or getattr(result, "is_error", False))
    structured = getattr(result, "structuredContent", None) or getattr(
        result, "structured_content", None
    )
    if structured is not None:
        return is_error, structured
    texts = [getattr(c, "text", "") for c in getattr(result, "content", []) or []]
    joined = "\n".join(texts)
    try:
        return is_error, json.loads(joined)
    except json.JSONDecodeError:
        return is_error, joined


def _summary(data: Any) -> str:
    if isinstance(data, dict) and "result" in data and len(data) == 1:
        data = data["result"]
    if isinstance(data, list):
        return f"list[{len(data)}]"
    if isinstance(data, dict):
        parts = []
        for k, v in data.items():
            if isinstance(v, list):
                parts.append(f"{k}[{len(v)}]")
            elif isinstance(v, (bool, int)) or (isinstance(v, str) and len(v) <= 30):
                parts.append(f"{k}={v}")
        return ", ".join(parts)[:160]
    return str(data)[:160]


def _find(data: Any, key: str) -> list[Any]:
    found: list[Any] = []
    if isinstance(data, dict):
        for k, v in data.items():
            if k == key:
                found.append(v)
            found.extend(_find(v, key))
    elif isinstance(data, list):
        for v in data:
            found.extend(_find(v, key))
    return found


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--course", type=int)
    ap.add_argument("--only")
    args = ap.parse_args()
    only = set(args.only.split(",")) if args.only else None

    OUT.mkdir(parents=True, exist_ok=True)
    mcp = build_server()
    literals = _literals()
    results: dict[str, Any] = {}
    failures = 0

    async def call(name: str, arguments: dict[str, Any] | None = None) -> Any:
        nonlocal failures
        if only and name not in only:
            return None
        start = time.monotonic()
        try:
            is_error, data = _payload(await mcp.call_tool(name, arguments or {}))
        except Exception as exc:  # noqa: BLE001 - 스모크는 계속 진행한다
            is_error, data = True, f"{type(exc).__name__}: {exc}"
        took = time.monotonic() - start
        text = json.dumps(data, ensure_ascii=False, default=str)
        (OUT / f"{name}.json").write_text(text, encoding="utf-8")
        leaks = sum(text.count(v) for v in literals)
        phones, ips = len(PHONE.findall(text)), len(IPV4.findall(text))
        flag = "ERR " if is_error else "ok  "
        failures += is_error
        pii = f" PII(literal={leaks}, phone={phones}, ip={ips})" if leaks or phones or ips else ""
        detail = str(data)[:200] if is_error else _summary(data)
        print(f"{flag}{name:20} {took:5.1f}s {len(text):7}B  {detail}{pii}")
        results[name] = None if is_error else data
        return results[name]

    await call("server_info")
    await call("auth_status")
    courses = await call("list_courses") or []
    course_list = courses.get("result", courses) if isinstance(courses, dict) else courses
    course_id = args.course or next(
        (c["course_id"] for c in course_list if isinstance(c, dict) and c.get("curricular")), None
    )
    print(f"     (대상 강좌 course_id={course_id})")

    outline = await call("get_course_outline", {"course_id": course_id}) if course_id else None
    notices = await call("list_notices") or {}
    items = notices.get("items", []) if isinstance(notices, dict) else []
    if items:
        await call(
            "get_notice",
            {"board_cmid": items[0]["board_cmid"], "article_id": items[0]["article_id"]},
        )
    await call("list_deadlines", {"days": 30})
    await call("list_todo", {"days": 30, "max_checks": 5})

    acts = [a for a in _find(outline, "activities") for a in (a or [])] if outline else []
    by_type: dict[str, list[Any]] = {}
    for a in acts:
        if isinstance(a, dict):
            by_type.setdefault(a.get("type", ""), []).append(a.get("cmid"))
    if by_type.get("assign"):
        await call("get_assignment", {"cmid": by_type["assign"][0]})
    if course_id:
        await call("list_quizzes", {"course_id": course_id})
        await call("get_progress", {"course_id": course_id})
        await call("get_grades", {"course_id": course_id})
    if by_type.get("folder"):
        await call("list_folder", {"cmid": by_type["folder"][0]})
    if by_type.get("ubfile"):
        await call(
            "get_material_text", {"cmid": by_type["ubfile"][0], "pages": "1-2", "max_chars": 2000}
        )

    print(f"\n결과 저장: {OUT.relative_to(ROOT)}/  (실패 {failures}건)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
