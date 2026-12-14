#!/usr/bin/env python3
"""실사이트 캡처를 익명화해 테스트 픽스처로 만든다.

입력은 `.private/site/raw/` 아래 파일이다. 이 디렉터리는 gitignore 대상이다.
- `*.json`: 브라우저에서 본문 영역만 잘라 받은 캡처. `{"html": ..., "names": [...]}` 형식이고,
  스크립트 제거, 자유 서술 본문 교체, 진도 페이지 개인정보 표 교체는 캡처 단계에서 이미 끝났다.
- `*.ics`: iCal 피드 원문

출력은 `tests/fixtures/<같은 상대 경로>.html` 또는 `.ics`이다.

치환 규칙:
1. `.private/anonymize.json`의 `literals`에 적힌 실제 값(본인 이름, 학번, user id 등)을
   대응값으로 바꾼다.
   이 파일은 커밋하지 않는다. 그래서 이 스크립트에는 실제 값이 들어 있지 않다.
2. 캡처에서 모은 사람 이름(교수, 작성자, 채점자)을 `인물A`, `인물B` …로 바꾼다.
   대응표는 `.private/anonymize_names.json`에 저장해서
   파일이 달라도 같은 이름은 같은 가명이 되게 한다.
3. 강좌 학수번호와 분반(`12345_001`)을 가짜 번호로 바꾼다. 대응표는 같은 파일에 저장한다.
4. 정규식으로 이메일, 전화번호, IPv4, sesskey, authtoken, userid, 사용자 프로필 id를 바꾼다.

사용법: uv run python scripts/anonymize_fixture.py   (또는 python3 scripts/anonymize_fixture.py)
"""

from __future__ import annotations

import json
import re
import string
import sys
from pathlib import Path
from urllib.parse import quote, quote_plus

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / ".private" / "site" / "raw"
OUT = ROOT / "tests" / "fixtures"
LITERALS = ROOT / ".private" / "anonymize.json"
REGISTRY = ROOT / ".private" / "anonymize_names.json"

REGEX_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"), "user@example.com"),
    (re.compile(r"\b01[016789][- .]?\d{3,4}[- .]?\d{4}\b"), "010-0000-0000"),
    (re.compile(r"\b0\d{1,2}-\d{3,4}-\d{4}\b"), "02-000-0000"),
    (re.compile(r"\b(?!192\.0\.2\.)(?:\d{1,3}\.){3}\d{1,3}\b"), "192.0.2.1"),
    (re.compile(r"(sesskey[\"']?\s*[=:]\s*[\"']?)[A-Za-z0-9]{6,}"), r"\1REDACTED"),
    (re.compile(r"(name=\"sesskey\"\s+value=\")[^\"]+"), r"\1REDACTED"),
    # 작성자 옆 교번·학번 등 괄호 속 긴 숫자: "홍길동 (201600000)"
    (re.compile(r"\((\s*)\d{8,10}(\s*)\)"), r"(\g<1>000000000\g<2>)"),
    (re.compile(r"(authtoken=)[A-Za-z0-9]+"), r"\1TOKEN"),
    (re.compile(r"(userid=)\d+"), r"\g<1>100000"),
    (re.compile(r"(useridlistid=)[A-Za-z0-9]+"), r"\g<1>LISTID"),
    (re.compile(r"(/user/(?:view|profile|edit)\.php\?id=)\d+"), r"\g<1>100000"),
]
COURSE_CODE = re.compile(r"\b(\d{5})_(\d{3})\b")
# iCal DESCRIPTION과 접힌 줄(공백으로 시작하는 다음 줄들)까지
ICS_DESCRIPTION = re.compile(r"^DESCRIPTION:.*?\r?\n(?:[ \t].*?\r?\n)*", re.MULTILINE)


def load_json(path: Path, default: dict) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def pseudonym(index: int) -> str:
    letters = string.ascii_uppercase
    return "인물" + (
        letters[index] if index < 26 else letters[index // 26 - 1] + letters[index % 26]
    )


def encoded_forms(value: str) -> list[str]:
    """URL·href 안에 들어갈 수 있는 퍼센트 인코딩 형태들 (대문자·소문자 hex, 공백 %20/+)."""
    forms: set[str] = set()
    for safe in ("", "/"):
        upper = quote(value, safe=safe)
        forms.update({upper, re.sub(r"%[0-9A-F]{2}", lambda m: m.group(0).lower(), upper)})
        forms.add(quote_plus(value, safe=safe))
    forms.discard(value)
    return sorted(forms, key=len, reverse=True)


def replace_everywhere(text: str, mapping: dict[str, str]) -> str:
    """원문과 퍼센트 인코딩 형태를 모두 치환한다. 긴 것부터 바꿔야 부분 문자열 충돌이 없다."""
    for real in sorted(mapping, key=len, reverse=True):
        fake = mapping[real]
        for enc in encoded_forms(real):
            text = text.replace(enc, quote(fake, safe=""))
        text = text.replace(real, fake)
    return text


def anonymize(text: str, literals: dict[str, str], registry: dict) -> str:
    # 1. 실제 값 (원문과 URL 인코딩 형태 모두)
    text = replace_everywhere(text, literals)
    # 2. 사람 이름
    text = replace_everywhere(text, registry["names"])

    # 3. 학수번호_분반
    def course(m: re.Match[str]) -> str:
        real = m.group(0)
        codes = registry["courses"]
        if real not in codes:
            codes[real] = f"{90001 + len(codes)}_001"
        return codes[real]

    text = COURSE_CODE.sub(course, text)
    # 4. 정규식
    for pattern, repl in REGEX_RULES:
        text = pattern.sub(repl, text)
    return text


def main() -> int:
    if not RAW.exists():
        print(f"원본 디렉터리가 없습니다: {RAW}", file=sys.stderr)
        return 1
    literals: dict[str, str] = load_json(LITERALS, {"literals": {}})["literals"]
    registry = load_json(REGISTRY, {"names": {}, "courses": {}})
    registry.setdefault("names", {})
    registry.setdefault("courses", {})

    sources = sorted(RAW.rglob("*.json")) + sorted(RAW.rglob("*.ics"))
    # 이름을 먼저 모두 등록해 파일 순서와 무관하게 같은 가명을 쓴다
    for src in sources:
        if src.suffix != ".json":
            continue
        for name in json.loads(src.read_text(encoding="utf-8")).get("names", []):
            name = name.strip()
            if name and name not in literals and name not in registry["names"]:
                registry["names"][name] = pseudonym(len(registry["names"]))

    for src in sources:
        rel = src.relative_to(RAW)
        if src.suffix == ".json":
            body = json.loads(src.read_text(encoding="utf-8"))["html"]
            dst = OUT / rel.with_suffix(".html")
        else:
            body = ICS_DESCRIPTION.sub(
                "DESCRIPTION:설명 예시 텍스트입니다.\r\n", src.read_text(encoding="utf-8")
            )
            dst = OUT / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_text(anonymize(body, literals, registry), encoding="utf-8")
        print(f"{rel} -> {dst.relative_to(ROOT)}")

    REGISTRY.write_text(json.dumps(registry, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
